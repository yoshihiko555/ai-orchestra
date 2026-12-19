#!/usr/bin/env python3
"""PostToolUse:Bash hook: Codex / agy CLI 呼び出しを検出し cli_call を記録する。"""

from __future__ import annotations

import dataclasses
import os
import re
import stat
import sys
from pathlib import Path

_hook_dir = os.path.dirname(os.path.abspath(__file__))
if _hook_dir not in sys.path:
    sys.path.insert(0, _hook_dir)

_orchestra_dir = os.environ.get("AI_ORCHESTRA_DIR", "")
if _orchestra_dir:
    _core_hooks = os.path.join(_orchestra_dir, "packages", "core", "hooks")
    if _core_hooks not in sys.path:
        sys.path.insert(0, _core_hooks)
    _audit_hooks = os.path.join(_orchestra_dir, "packages", "audit", "hooks")
    if _audit_hooks not in sys.path:
        sys.path.insert(0, _audit_hooks)

from event_logger import (
    emit_event,
    load_trace_state,
    resolve_project_root_from_hook_data,
)
from hook_common import (
    open_directory_nofollow,
    read_hook_input,
    read_regular_file_bytes,
    safe_hook_execution,
)
from secret_masking import mask_secrets as _mask_secrets

# ---------------------------------------------------------------------------
# CLI detection patterns
# ---------------------------------------------------------------------------

_CLI_COMMAND_PREFIX = (
    r"(?:^|[;&|])[ \t]*"
    r"(?:timeout[ \t]+\d+(?:\.\d+)?[smhd]?[ \t]+)?"
    r"(?:\w+=[^\s;&|]+[ \t]+)*"
    r"(?!\w+=)(?:[^\s'\";&|<>()]*/)?"
)

CODEX_EXEC_RE = re.compile(
    _CLI_COMMAND_PREFIX + r"codex[ \t]+exec(?=[\s;&|<>]|$)",
    re.IGNORECASE | re.MULTILINE,
)

# heredoc の開始演算子（`<<[-]DELIM`）を検出するパターン。デリミタはクォート
# あり（任意の記号を含む。issue: 記号入り delimiter 対応）とクォートなし
# （シェルの区切り文字・括弧類を除く）の両方に対応する。
# `(?<!<)` / `(?!<)` は here-string（`<<<word`）を heredoc として誤認しない
# ためのガード（`<<` の直前・直後が `<` の場合は here-string の一部とみなし
# マッチさせない。issue: here-string 誤マスク対応）。
_HEREDOC_OPEN_RE = re.compile(
    r"(?<!<)<<(?!<)(-)?\s*(?:'([^'\n]*)'|\"([^\"\n]*)\"|([^\s'\"<>|&;()]+))"
)

# コマンド区切り文字（改行 / `;` / `|` / `&`）。`&&` / `||` もこの集合に含まれる
# 文字の並びとして扱われるため、区切り検出には十分。
_COMMAND_SEPARATOR_CHARS = frozenset("\n;|&")
_SHELL_WORD_BOUNDARIES = frozenset(" \t\n;|&<>()")
_SHELL_COMMENT_MASK_CHAR = "\0"

# codex exec 呼び出しが PROMPT_FILE 経由（`"$(cat "$VAR")"`）で prompt を渡す形式
# （シェルインジェクション対策。詳細は `.claude/skills/codex-system/SKILL.md` 参照）
CODEX_PROMPT_FILE_ARG_RE = re.compile(
    r'codex\s+exec\b.*?"\$\(cat\s+"\$\{?(\w+)\}?"\)"',
    re.DOTALL | re.IGNORECASE,
)

# codex exec 呼び出しが PROMPT_FILE をリテラル絶対パスで渡す形式
# （`"$(cat '<絶対パス>')"` / `"$(cat "<絶対パス>")"`）。書き出し（heredoc）と
# `codex exec` が別々の Bash 呼び出しになるケース（`.claude/skills/codex-system/SKILL.md`
# の「prompt の shell-safe 渡し」参照）では、同一コマンド文字列内に heredoc 本文が
# 存在しないため、`CODEX_PROMPT_FILE_ARG_RE`（`"$VAR"` 形式）では抽出できない。
# シングルクォート形式はエスケープ不要（パス自体にシングルクォートは含まれない
# 前提）。ダブルクォート形式は `$` / バッククォートを含むパスを除外する
# （それらはシェル展開・コマンド置換の対象であり、リテラルパスとは区別できない
# ため、変数形式 `CODEX_PROMPT_FILE_ARG_RE` 側に処理を譲る）。
CODEX_PROMPT_FILE_PATH_ARG_RE = re.compile(
    r"codex\s+exec\b.*?\"\$\(cat\s+(?:'([^'\n]+)'|\"([^\"$`\n]+)\")\)\"",
    re.DOTALL | re.IGNORECASE,
)

_SHELL_WORD = r"""(?:[^\s'"<>;&|]|'[^']*'|"(?:[^"\\]|\\.)*")+"""
_LONG_MODEL_OPTION = r"--model(?:[ \t]+|=)"
_CODEX_MODEL_OPTION = rf"(?:{_LONG_MODEL_OPTION}|-m[ \t]+)"
_CODEX_DIRECT_PROMPT_RE = re.compile(
    rf"""codex[ \t]+exec\s+(?:{_CODEX_MODEL_OPTION}{_SHELL_WORD}\s+)*(?:"([^"]+)"|'([^']+)')\s*$"""
)
_SHELL_SPACE = r"(?:[ \t]|\\\n)"
_AGY_PROMPT_VALUE_PREFIX = rf"(?:=|{_SHELL_SPACE}+)"
_AGY_PROMPT_FILE_ARG_RE = re.compile(
    _AGY_PROMPT_VALUE_PREFIX + r"\"\$\(cat\s+(?:'([^'\n]+)'|\"([^\"$`\\\n]+)\")\)\""
)
_AGY_PROMPT_VALUE_RE = re.compile(
    _AGY_PROMPT_VALUE_PREFIX + r"""(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([^\s'"<>;&|]+))""",
    re.DOTALL,
)
_LITERAL_SHELL_PATH = r"""(?:'[^'\n]+'|"[^"$`\\\n]+"|/[\w./-]+)"""
_AGY_STDOUT_REDIRECT_RE = re.compile(
    rf"(?<!\S)1?(?P<operator>>)[ \t]*(?P<path>{_LITERAL_SHELL_PATH})"
    rf"(?:{_SHELL_SPACE}+2>[ \t]*{_LITERAL_SHELL_PATH})?{_SHELL_SPACE}*$"
)
_AGY_EXIT_REDIRECT_RE = re.compile(
    rf"[;\n]\s*echo[ \t]+\$\?[ \t]*>[ \t]*(?P<path>{_LITERAL_SHELL_PATH})(?=[ \t]*(?:[;\n]|$))"
)

# `_read_codex_prompt_file` が読み込みを許可するファイル名の prefix。
# `mktemp "${TMPDIR:-/tmp}/codex-prompt.XXXXXX"` の命名規約に従う一時ファイルに限定し、
# hook がコマンド文字列中の任意パスを読んで監査ログへ書き写すことを防ぐ。
CODEX_PROMPT_FILE_BASENAME_PREFIX = "codex-prompt."

# agy の標準手順（`DIR=$(mktemp -d "${TMPDIR:-/tmp}/agy.XXXXXX")` 配下の `prompt.txt`）で
# 読み込みを許可するファイル名と親ディレクトリ名。
AGY_PROMPT_FILE_BASENAME = "prompt.txt"
_AGY_TEMP_DIR_RE = re.compile(r"agy\.[A-Za-z0-9]{6}")

# プロンプトや agy の実行結果のファイルを読み込む際の上限（1 MiB）。
# 暴走・巨大ファイルの読み込みによるメモリ膨張・ログ肥大化を防ぐ。
CODEX_PROMPT_FILE_MAX_BYTES = 1024 * 1024

# テレメトリ用のプロンプトと agy の回答の上限文字数（暴走・巨大 heredoc 本文からの防御。KPI/調査用途では
# 全文である必要はなく、上限超過分は切り詰める）
MAX_PROMPT_CHARS = 20000

# agy（Antigravity CLI）は `-p` / `--print` / `--prompt` を伴う呼び出しだけを対象にする
# （`agy models` や `--prompt-interactive` は記録しない）。gemini は検出しない。
AGY_EXEC_RE = re.compile(
    _CLI_COMMAND_PREFIX
    + rf"agy(?=[ \t]+-)(?:[ \t]+(?!--(?=\s|$)){_SHELL_WORD})*?"
    + r"[ \t]+(?:-p(?=\s|$)|--(?:print|prompt)(?=[=\s]|$))",
    re.IGNORECASE | re.MULTILINE,
)

# ---------------------------------------------------------------------------
# heredoc scanning（行単位の単一パス scanner）
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _HeredocBlock:
    """heredoc ブロック 1 個分の走査結果。"""

    start_line: int
    end_line: int
    opener_line: str
    dash: bool
    delimiter: str
    quoted: bool
    body_lines: tuple[str, ...]
    terminated: bool


def _find_heredoc_terminator(
    lines: list[str], start: int, delimiter: str, dash: bool
) -> int | None:
    """heredoc 本文の終端行を探す。

    bash 仕様では、plain heredoc（dash なし）の終端行は行全体が delimiter と
    完全一致する場合のみ認められる（末尾に空白があれば本文として扱われ、
    そこで終端しない）。`<<-` の場合のみ、先頭タブを除去した上で比較する
    （dash 形式でも末尾の空白は許容しない）。

    Args:
        lines: コマンドを改行分割した行リスト。
        start: 探索を開始する行インデックス（heredoc 本文の先頭行）。
        delimiter: 終端デリミタ文字列。
        dash: `<<-` 形式か否か。

    Returns:
        終端行のインデックス。見つからなければ None。
    """
    for index in range(start, len(lines)):
        candidate = lines[index].lstrip("\t") if dash else lines[index]
        if candidate == delimiter:
            return index
    return None


def _scan_heredocs(command: str) -> list[_HeredocBlock]:
    """command 中の heredoc ブロックを行単位の単一パスで走査する。

    正規表現の遅延 DOTALL マッチによる二次時間の悪化（終端のない heredoc
    opener が多数連結された入力で、各 opener から残り全体を再走査してしまう
    問題）を避けるため、行を 1 回だけ順に走査する。あるブロックの本文を
    消費したら、次のブロック探索はその直後の行から再開するため、同じ行を
    複数回スキャンしない（全体で O(行数) に収まる）。

    Args:
        command: Bash コマンド文字列。

    Returns:
        検出した heredoc ブロックのリスト（出現順）。
    """
    lines = command.split("\n")
    total_lines = len(lines)
    blocks: list[_HeredocBlock] = []
    index = 0
    while index < total_lines:
        line = lines[index]
        open_match = _HEREDOC_OPEN_RE.search(line)
        if open_match is not None and "#" in line:
            comment_start = _mask_shell_literals(line).find(_SHELL_COMMENT_MASK_CHAR)
            if comment_start != -1 and open_match.end() > comment_start:
                open_match = None
        if open_match is None:
            index += 1
            continue
        dash = bool(open_match.group(1))
        # クォート済みデリミタ（`'...'` / `"..."`）か否か。unquoted delimiter
        # では bash が変数展開・command substitution を実行してから書き込む
        # ため、生の本文と実際の展開後の内容が一致しない
        # （`_extract_heredoc_content` はこのフラグを見て unquoted の場合は
        # 本文抽出を拒否し、安全側（prompt None 扱い）へ倒す）。
        quoted = open_match.group(2) is not None or open_match.group(3) is not None
        delimiter = open_match.group(2) or open_match.group(3) or open_match.group(4) or ""
        body_start = index + 1
        terminator_index = _find_heredoc_terminator(lines, body_start, delimiter, dash)
        terminated = terminator_index is not None
        body_end = terminator_index if terminated else total_lines
        blocks.append(
            _HeredocBlock(
                start_line=index,
                end_line=body_end if terminated else total_lines - 1,
                opener_line=lines[index],
                dash=dash,
                delimiter=delimiter,
                quoted=quoted,
                body_lines=tuple(lines[body_start:body_end]),
                terminated=terminated,
            )
        )
        index = (terminator_index + 1) if terminated else total_lines
    return blocks


_HEREDOC_MASK_CHAR = "#"


def _mask_heredoc_bodies(command: str) -> str:
    """CLI 呼び出し検出専用に heredoc 本文をマスクした文字列を返す。

    heredoc は PROMPT_FILE への書き込みだけでなく、無関係なファイル
    （例: ドキュメント生成コマンドが `codex-system` スキルの例文を書き込む場合）
    にも使われる。その本文中に偶然 `codex exec` のような呼び出し例が含まれると、
    `CODEX_EXEC_RE` 等の行頭アンカー検出が誤って実行呼び出しと判定してしまう。

    本文の各行を同じ長さの placeholder 文字に置換して呼び出し検出に使うことで、
    この誤検知を防ぐ（prompt 抽出には本関数の戻り値ではなく元の command を
    使うこと。heredoc 本文そのものが抽出対象になるケースがあるため）。

    行数・各行の文字数を変更しないため、戻り値中の文字位置は元の command と
    完全に一致する（`_exec_command_segment` が検出位置をそのまま command へ
    適用できる前提になっている）。

    Args:
        command: Bash コマンド文字列。

    Returns:
        heredoc 本文をマスクした文字列（CLI 呼び出し検出専用）。
    """
    blocks = _scan_heredocs(command)
    if not blocks:
        return command
    lines = command.split("\n")
    for block in blocks:
        body_start = block.start_line + 1
        body_end = block.end_line if block.terminated else len(lines)
        for line_index in range(body_start, body_end):
            lines[line_index] = _HEREDOC_MASK_CHAR * len(lines[line_index])
    return "\n".join(lines)


def _mask_shell_literals(command: str) -> str:
    """引用符内・エスケープされた構文・コメントを隠し、元の文字位置を保つ。"""
    result_chars: list[str] = []
    quote_char: str | None = None
    escaped = False
    at_word_start = True
    in_comment = False
    for char in command:
        if in_comment:
            if char != "\n":
                result_chars.append(_SHELL_COMMENT_MASK_CHAR)
                continue
            in_comment = False
        if escaped:
            escaped = False
            if char == "\n" and quote_char is None:
                result_chars[-1] = " "
                result_chars.append(" ")
            else:
                result_chars.append("#")
                at_word_start = False
        elif quote_char is not None:
            if char == quote_char:
                quote_char = None
                result_chars.append(char)
                continue
            if char == "\\" and quote_char == '"':
                escaped = True
            result_chars.append("#")
        elif char == "#" and at_word_start:
            in_comment = True
            result_chars.append(_SHELL_COMMENT_MASK_CHAR)
        elif char == "\\":
            escaped = True
            result_chars.append(char)
        else:
            if char in ("'", '"'):
                quote_char = char
            at_word_start = char in _SHELL_WORD_BOUNDARIES
            result_chars.append(char)
    return "".join(result_chars)


def _detection_command(command: str) -> str:
    """CLI 呼び出し検出専用の文字列を返す。

    heredoc 本文・引用符内のテキスト・コメントをマスクする。元の文字列と同じ長さを
    保つため、戻り値中でマッチした位置は元の `command` に
    そのまま適用できる（`_exec_command_segment` が利用する）。

    Args:
        command: 元の Bash コマンド文字列。

    Returns:
        検出専用にマスクした文字列。
    """
    return _mask_shell_literals(_mask_heredoc_bodies(command))


def _find_segment_end(detection_command: str, start: int) -> int:
    """マスク済みのコマンドから最初の区切り文字・コメントの位置を返す。"""
    for index in range(start, len(detection_command)):
        char = detection_command[index]
        if char in _COMMAND_SEPARATOR_CHARS or char == _SHELL_COMMENT_MASK_CHAR:
            return index
    return len(detection_command)


def _last_separator_before(text: str, end: int) -> int:
    """`end` より前にある、引用符外の最後のコマンド区切り文字の直後位置を返す。

    引用符外の区切り文字が見つからなければ `0`（文字列先頭）を返す。

    Args:
        text: 走査対象の文字列（heredoc opener 行など、1行分の文字列を想定）。
        end: 走査を終了する文字位置（この位置自身は含まない）。

    Returns:
        最後に見つかった区切り文字の直後の位置。見つからなければ `0`。
    """
    quote_char: str | None = None
    escaped = False
    index = 0
    last_boundary = 0
    while index < end:
        char = text[index]
        if quote_char == "'":
            if char == "'":
                quote_char = None
        elif quote_char == '"':
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quote_char = None
        elif char in ("'", '"'):
            quote_char = char
        elif char in _COMMAND_SEPARATOR_CHARS:
            last_boundary = index + 1
        index += 1
    return last_boundary


def _heredoc_producer_is_cat(opener_line: str, assignment_match: re.Match[str]) -> bool:
    """heredoc opener 行の producer コマンドが bare `cat` であるかを検証する。

    `cat > "$VAR" <<DELIM`（redirect が先）と `cat <<DELIM > "$VAR"`
    （heredoc 演算子が先）の両語順に対応する。producer が `sed` 等の変換
    コマンドの場合、実際に対象変数へ書き込まれる内容は変換後であり heredoc
    ソースの本文とは異なるため、`cat`（引数なし、標準出力をそのまま対象変数へ
    書き込む形）以外は本文抽出の対象にしない。

    Args:
        opener_line: heredoc opener 行の文字列。
        assignment_match: `>` リダイレクト（対象変数への書き込み）のマッチ。

    Returns:
        producer が引数なしの `cat` であれば True。
    """
    heredoc_match = _HEREDOC_OPEN_RE.search(opener_line)
    if heredoc_match is None:
        return False
    operator_start = min(assignment_match.start(), heredoc_match.start())
    command_start = _last_separator_before(opener_line, operator_start)
    producer = opener_line[command_start:operator_start].strip()
    return producer == "cat"


def _exec_command_segment(command: str, exec_re: re.Pattern[str] = CODEX_EXEC_RE) -> str | None:
    """検出済み CLI 呼び出しのコマンド区間を返す。

    `CODEX_EXEC_RE`でマッチした呼び出しの開始位置から、
    引用符外にある最初のコマンド区切り（改行 / `;` / `|` / `&`）までを区間
    として切り出す。区切りが見つからなければコマンド末尾までを区間とする。

    prompt/model 抽出はこの区間内に限定して行うこと。区間外にある無関係な
    後続コマンド（例: 別の quoted な値や、後で実行される別コマンド）を
    実呼び出しの引数として誤抽出することを防ぐ。

    `_detection_command` は元の command と文字位置が完全一致するため、
    そこでマッチした位置をそのまま command 側の区間切り出しに使える。

    Args:
        command: 元の Bash コマンド文字列。

    Returns:
        コマンド区間の文字列。呼び出しが検出できなければ None。
    """
    detection_command = _detection_command(command)
    match = exec_re.search(detection_command)
    if match is None:
        return None
    segment_end = _find_segment_end(detection_command, match.end())
    return command[match.start() : segment_end]


# ---------------------------------------------------------------------------
# Prompt / model extraction
# ---------------------------------------------------------------------------


def _truncate_audit_text(text: str) -> str:
    """テレメトリに記録するプロンプトや回答を上限文字数へ切り詰める。

    必ず `_mask_secrets` を適用した後の文字列に対して呼び出すこと。マスク前に
    切り詰めると、ghp_/AKIA/AIza 等の固定長シークレットパターンが上限文字数の
    境界をまたぐ場合に断片化してマスク漏れを起こす（切り詰め→マスクの順序は
    危険。マスク→切り詰めの順序を守ること）。

    Args:
        text: マスク済みの文字列。

    Returns:
        上限以内の文字列。上限超過時は末尾に truncation マーカーを付与する。
    """
    if len(text) <= MAX_PROMPT_CHARS:
        return text
    return text[:MAX_PROMPT_CHARS] + "...[truncated]"


def _extract_heredoc_content(command: str, var_name: str) -> str | None:
    """PROMPT_FILE 形式の heredoc 書き込みから本文を抽出する。

    `cat > "$VAR" <<'DELIM' ... DELIM`（および `cat <<'DELIM' > "$VAR"` の
    ようにリダイレクトと heredoc 演算子の順序が逆のケースも含む）形式の
    ブロックを同一コマンド文字列内から探し、本文を返す。ファイルシステムへの
    アクセスは行わない（呼び出し時点でファイルが既に削除・変更されていても
    安定して抽出できるため、かつ任意パス読み取りのリスクを避けるため）。

    `<<-` 形式（インデント除去付き heredoc）では、本文がタブでインデント
    されていても対応する。bash の `<<-` 仕様に合わせ、本文各行の先頭タブのみを
    除去する（スペースは除去しない）。

    末尾の改行のみを除去する（`$(cat ...)` によるコマンド置換が末尾改行だけを
    取り除く挙動に合わせるため）。本文中の先頭・末尾の水平空白（スペース）は
    意味のある prompt の一部として保持する。

    `_scan_heredocs` はトップレベル heredoc ブロックのみを検出する（あるブロック
    の本文内に別の heredoc らしき文字列が含まれていても、それは外側ブロックの
    本文としてまとめて消費され、独立したブロックにはならない）。これにより、
    ドキュメント生成用 heredoc の本文中に同じ変数名の PROMPT_FILE 形式の例文が
    含まれていても、その例文側を実呼び出しの heredoc と誤認しない
    （opener 行に `>\\s*"?\\$\\{?VAR\\}?"?` が一致するブロックだけを対象にする
    ため）。

    対象変数への書き込みに一致した最初のブロックが見つかった時点で、以下の
    2条件のいずれかを満たさない場合は安全側へ倒し `None` を返す（それ以上
    後続ブロックを探索しない。別の無関係なブロックを誤って採用するリスクを
    避けるため）:

    - `quoted`: delimiter が quoted（`<<'DELIM'` / `<<"DELIM"`）であること。
      unquoted delimiter（`<<DELIM`）は bash が変数展開・command substitution
      を書き込み前に実行するため、生の本文を記録すると実際に送信された内容と
      監査ログが乖離する（安全に展開結果を再現できないため記録自体を諦める）。
    - producer が bare `cat`（`_heredoc_producer_is_cat`）であること。`sed` 等の
      変換コマンドが producer の場合、対象変数へ実際に書き込まれる内容は
      heredoc ソースとは異なる（変換後の内容が実際に送信される）。

    Args:
        command: Bash コマンド文字列。
        var_name: PROMPT_FILE 相当の変数名（`$` や `{}` を除いた素の名前）。

    Returns:
        heredoc 本文。検出できない、または上記条件を満たさない場合は None。
    """
    assignment_re = re.compile(r'>\s*"?\$\{?' + re.escape(var_name) + r'\}?"?')
    for block in _scan_heredocs(command):
        assignment_match = assignment_re.search(block.opener_line)
        if assignment_match is None:
            continue
        if not block.quoted:
            return None
        if not _heredoc_producer_is_cat(block.opener_line, assignment_match):
            return None
        body_lines = block.body_lines
        if block.dash:
            body_lines = tuple(line.lstrip("\t") for line in body_lines)
        content = "\n".join(body_lines).rstrip("\n")
        return content or None
    return None


def _is_agy_prompt_path(path: str) -> bool:
    """agy 標準手順の `<agy.XXXXXX>/prompt.txt` 形式のパスか判定する。"""
    prompt_path = Path(path)
    return prompt_path.name == AGY_PROMPT_FILE_BASENAME and bool(
        _AGY_TEMP_DIR_RE.fullmatch(prompt_path.parent.name)
    )


def _read_agy_file(path: Path) -> str | None:
    if (
        not path.is_absolute()
        or ".." in path.parts
        or not _AGY_TEMP_DIR_RE.fullmatch(path.parent.name)
    ):
        return None

    try:
        # macOS の /tmp のような別名は、実行ディレクトリより上でだけ解決する。
        resolved_parent = os.path.realpath(path.parent.parent, strict=True)
        owner_uid = os.geteuid()
        with open_directory_nofollow(resolved_parent, (path.parent.name,)) as directory_fd:
            directory = os.fstat(directory_fd)
            if directory.st_uid != owner_uid or stat.S_IMODE(directory.st_mode) != 0o700:
                return None
            # FIFO は fstat より先に open で待つことがある。
            file_fd = os.open(
                path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd
            )
            try:
                file_info = os.fstat(file_fd)
                if (
                    not stat.S_ISREG(file_info.st_mode)
                    or file_info.st_uid != owner_uid
                    or file_info.st_size > CODEX_PROMPT_FILE_MAX_BYTES
                ):
                    return None
                with os.fdopen(file_fd, "rb", closefd=False) as stream:
                    raw = stream.read(CODEX_PROMPT_FILE_MAX_BYTES + 1)
            finally:
                os.close(file_fd)
    except (OSError, RuntimeError, ValueError):
        return None
    if len(raw) > CODEX_PROMPT_FILE_MAX_BYTES:
        return None
    return raw.decode("utf-8", errors="replace")


def _read_codex_prompt_file(path: str, *, allow_agy: bool = False) -> str | None:
    """PROMPT_FILE のリテラル絶対パスから prompt 本文を安全に読み込む。

    書き出し（heredoc）と `codex exec` が別々の Bash 呼び出しになる形式
    （`"$(cat '<絶対パス>')"`）では、prompt 抽出をコマンド文字列の静的解析だけで
    完結できない（heredoc 本文が別の Bash 呼び出しにあり、同一 command 文字列内に
    存在しないため）。そのため実ファイルを読むが、hook がコマンド中の任意パスを
    読んで監査ログへ書き写すリスクを避けるため、以下を **すべて** 満たす場合に
    限って読み込む。いずれか一つでも満たさない、または I/O エラーが起きた場合は
    安全側へ倒し `None` を返す（呼び出し側はレガシーの引用符ベース抽出へは
    フォールバックしない。`$(cat ...)` という文字列そのものを prompt として
    記録してしまう不具合の再発を避けるため）。

    - 絶対パスであること
    - basename が `CODEX_PROMPT_FILE_BASENAME_PREFIX`（`codex-prompt.`）で
      始まること（`mktemp "${TMPDIR:-/tmp}/codex-prompt.XXXXXX"` の命名規約に
      従う一時ファイルのみを許可する）
    - シンボリックリンクをたどらず開ける通常ファイルであること
    - サイズが `CODEX_PROMPT_FILE_MAX_BYTES` 以下であること

    Args:
        path: `$(cat '...')` / `$(cat "...")` から取り出したリテラルパス。
        allow_agy: True なら一時ディレクトリにある `agy.XXXXXX/prompt.txt` も許可する。

    Returns:
        ファイル内容（utf-8、デコード不能なバイト列は `errors="replace"` で置換）。
        条件を満たさない、または読み込みに失敗した場合は None。
    """
    if not os.path.isabs(path):
        return None
    if allow_agy and _is_agy_prompt_path(path):
        return _read_agy_file(Path(path)) or None
    if not os.path.basename(path).startswith(CODEX_PROMPT_FILE_BASENAME_PREFIX):
        return None
    directory, filename = os.path.split(path)
    try:
        directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            raw = read_regular_file_bytes(directory_fd, filename, CODEX_PROMPT_FILE_MAX_BYTES)
        finally:
            os.close(directory_fd)
    except (OSError, ValueError):
        return None
    content = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    return content or None


def extract_codex_prompt(command: str) -> str | None:
    """codex exec コマンドからプロンプトを抽出する。

    直接埋め込み形式（`codex exec ... "prompt"`）、PROMPT_FILE 形式（同一 Bash
    呼び出し内で heredoc 書き込みと `codex exec` を行う
    `PROMPT_FILE=$(mktemp); cat > "$PROMPT_FILE" <<'X' ... X; codex exec ... "$(cat "$PROMPT_FILE")"`）、
    および PROMPT_FILE をリテラル絶対パスで渡す形式（書き出しと `codex exec` が
    別々の Bash 呼び出しになる `codex exec ... "$(cat '<絶対パス>')"`）の
    いずれにも対応する。

    検出済み `codex exec` 呼び出しのコマンド区間（`_exec_command_segment`）に
    限定して抽出を行う。区間を限定しない場合、同一 Bash 呼び出し内に後続の
    無関係なコマンド・quoted な値（例: 別の `"$(cat "$VAR")"`）があると、
    そちらを誤って実際のプロンプトとして抽出してしまう。

    PROMPT_FILE 形式（`"$VAR"`）の変数名特定はコマンド区間に対して行うが、
    heredoc 本文自体の抽出（`_extract_heredoc_content`）は元の command 全体に
    対して行う（heredoc は codex exec 呼び出しより前の行にあるため）。

    リテラル絶対パス形式（`"$(cat '<絶対パス>')"`）は、heredoc が別の Bash
    呼び出しに存在し command 文字列内から本文を復元できないため、
    `_read_codex_prompt_file` で実ファイルを読み込む。

    Args:
        command: Bash コマンド文字列。

    Returns:
        プロンプト文字列（未切り詰め）。検出できなければ None。
        呼び出し側で `_mask_secrets` 適用後に `_truncate_audit_text` で切り詰めること
        （マスク前の切り詰めはシークレットパターンの境界またぎ検知漏れを起こすため）。
    """
    segment = _exec_command_segment(command)
    if segment is None:
        return None

    prompt_file_match = CODEX_PROMPT_FILE_ARG_RE.search(segment)
    if prompt_file_match:
        # PROMPT_FILE 形式（`"$VAR"`）と判定した場合、legacy の引用符ベース抽出には
        # 委ねない。`"$(cat "$VAR")"` は入れ子の引用符を含むため、legacy パターンに
        # 通すと `$(cat` や `)` のような無意味な断片を誤抽出してしまう
        # （このメソッドが解決しようとしている元の不具合そのもの）。
        return _extract_heredoc_content(command, prompt_file_match.group(1))

    path_match = CODEX_PROMPT_FILE_PATH_ARG_RE.search(segment)
    if path_match:
        # リテラル絶対パス形式と判定した場合も、legacy の引用符ベース抽出には
        # 委ねない。読めなければ None を返し、`$(cat '...')` の文字列そのものを
        # prompt として記録しない。
        literal_path = path_match.group(1) or path_match.group(2) or ""
        return _read_codex_prompt_file(literal_path)

    patterns = [
        r'codex\s+exec\s+.*?--full-auto\s+"([^"]+)"',
        r"codex\s+exec\s+.*?--full-auto\s+'([^']+)'",
        r'codex\s+exec\s+.*?"([^"]+)"\s*(?:<\s*/dev/null\s*)?2>/dev/null',
        r"codex\s+exec\s+.*?'([^']+)'\s*(?:<\s*/dev/null\s*)?2>/dev/null",
    ]
    for pattern in patterns:
        match = re.search(pattern, segment, re.DOTALL)
        if match:
            return match.group(1).strip()
    match = _CODEX_DIRECT_PROMPT_RE.search(segment)
    return (match.group(1) or match.group(2)).strip() if match else None


def extract_agy_prompt(command: str) -> str | None:
    """agy のプロンプト引数または指定された一時ファイルから本文を抽出する。"""
    detection_command = _detection_command(command)
    match = AGY_EXEC_RE.search(detection_command)
    if match is None:
        return None
    end = _find_segment_end(detection_command, match.end())
    return _extract_agy_prompt_value(command[match.end() : end])


def _agy_prompt_file_path(prompt_argument: str) -> str | None:
    match = _AGY_PROMPT_FILE_ARG_RE.match(prompt_argument)
    return (match.group(1) or match.group(2)) if match else None


def _extract_agy_prompt_value(prompt_argument: str) -> str | None:
    prompt_path = _agy_prompt_file_path(prompt_argument)
    if prompt_path is not None:
        return _read_codex_prompt_file(prompt_path, allow_agy=True)
    match = _AGY_PROMPT_VALUE_RE.match(prompt_argument)
    if match is None:
        return None
    return (match.group(1) or match.group(2) or match.group(3) or "").strip() or None


def extract_model(command: str, exec_re: re.Pattern[str] = CODEX_EXEC_RE) -> str | None:
    """検出済み CLI 呼び出しの区間からモデル名を抽出する。"""
    segment = _exec_command_segment(command, exec_re)
    if segment is None:
        return None
    model_option = _CODEX_MODEL_OPTION if exec_re is CODEX_EXEC_RE else _LONG_MODEL_OPTION
    match = re.search(rf"(?<!\S){model_option}([^\s<>;&|]+)", _mask_shell_literals(segment))
    if match is None:
        return None
    model = segment[match.start(1) : match.end(1)]
    return model[1:-1] if model.startswith(("'", '"')) and model[-1] == model[0] else model


def _literal_shell_path(word: str) -> Path:
    return Path(word[1:-1] if word.startswith(("'", '"')) else word)


def _read_agy_redirected_result(
    command: str, detection_command: str, prompt_start: int, segment_end: int
) -> tuple[int, str] | None:
    prompt_argument = command[prompt_start:segment_end]
    prompt_path = _agy_prompt_file_path(prompt_argument)
    stdout_redirect = _AGY_STDOUT_REDIRECT_RE.search(prompt_argument)
    exit_redirect = _AGY_EXIT_REDIRECT_RE.match(command, segment_end)
    if not (prompt_path and _is_agy_prompt_path(prompt_path) and stdout_redirect and exit_redirect):
        return None
    if detection_command[prompt_start + stdout_redirect.start("operator")] != ">":
        return None

    directory = Path(prompt_path).parent
    stdout_path = _literal_shell_path(stdout_redirect.group("path"))
    exit_path = _literal_shell_path(exit_redirect.group("path"))
    if stdout_path != directory / "out.md" or exit_path != directory / "exit":
        return None

    recorded_exit = _read_agy_file(exit_path)
    if recorded_exit is None:
        return None
    try:
        exit_code = int(recorded_exit.strip())
    except ValueError:
        return None
    return exit_code, _read_agy_file(stdout_path) or ""


def _classify_error(exit_code: int, output: str) -> str | None:
    """エラー種別を推定する。

    Args:
        exit_code: プロセスの終了コード。
        output: プロセスの標準出力（stderr 併合含む）。

    Returns:
        エラー種別（"timeout" / "auth" / "not_found" / "rate_limit" / "unknown"）。
        exit_code が 0 の場合は None。
    """
    if exit_code == 0:
        return None
    output_lower = output.lower()
    if "timeout" in output_lower or "timed out" in output_lower:
        return "timeout"
    if "auth" in output_lower or "unauthorized" in output_lower or "403" in output_lower:
        return "auth"
    if "not found" in output_lower or "command not found" in output_lower:
        return "not_found"
    if "rate limit" in output_lower or "429" in output_lower:
        return "rate_limit"
    return "unknown"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


@safe_hook_execution
def main() -> None:
    """PostToolUse:Bash hook のエントリポイント。

    Bash コマンドから Codex / agy CLI 呼び出しを検出し、
    cli_call イベントを統一ログに書き出す。
    """
    data = read_hook_input()

    if data.get("tool_name") != "Bash":
        return

    tool_input = data.get("tool_input", {})
    tool_response = data.get("tool_response", {})
    command = tool_input.get("command", "")
    output = tool_response.get("stdout", "") or tool_response.get("content", "")

    detection_command = _detection_command(command)
    is_codex = bool(CODEX_EXEC_RE.search(detection_command))
    agy_match = None if is_codex else AGY_EXEC_RE.search(detection_command)
    if not is_codex and agy_match is None:
        return

    redirected_result = None
    if agy_match is None:
        tool = "codex"
        prompt = extract_codex_prompt(command)
        model = extract_model(command) or ""
    else:
        tool = "antigravity"
        segment_end = _find_segment_end(detection_command, agy_match.end())
        prompt = _extract_agy_prompt_value(command[agy_match.end() : segment_end])
        if prompt:
            redirected_result = _read_agy_redirected_result(
                command, detection_command, agy_match.end(), segment_end
            )
        model = extract_model(command, AGY_EXEC_RE) or ""

    if not prompt:
        return

    # マスク（シークレット除去）→ 切り詰めの順序を必ず守る。切り詰め後にマスクすると
    # 固定長シークレットパターンが上限文字数の境界をまたいだ場合に検知漏れする。
    masked_prompt = _mask_secrets(prompt)
    prompt = _truncate_audit_text(masked_prompt)

    # exit_code は明示的に欠落判定する（デフォルト 0 だと失敗時の success 誤判定が起きる）
    exit_code = tool_response.get("exit_code")
    if redirected_result is not None:
        exit_code, output = redirected_result
    success = exit_code == 0 and bool(output)
    error_type = (
        _classify_error(exit_code, output) if (not success and exit_code is not None) else None
    )
    response = _mask_secrets(output)
    if redirected_result is not None:
        response = _truncate_audit_text(response)

    duration_ms = tool_response.get("duration_ms")

    session_id = str(data.get("session_id", ""))
    root = resolve_project_root_from_hook_data(data)
    trace = load_trace_state(project_dir=root)
    tid = trace.get("tid", "")

    emit_event(
        "cli_call",
        {
            "tool": tool,
            "model": model,
            "prompt": prompt,
            "response": response,
            "success": success,
            "exit_code": exit_code,
            "error_type": error_type,
            "duration_ms": duration_ms,
            "retry_count": 0,
        },
        session_id=session_id,
        tid=tid,
        project_dir=root,
    )


if __name__ == "__main__":
    main()
