"""audit hook ロジックのユニットテスト。"""

from __future__ import annotations

import io
import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

from tests.module_loader import REPO_ROOT, load_module

_audit_hooks = str(REPO_ROOT / "packages" / "audit" / "hooks")
_core_hooks = str(REPO_ROOT / "packages" / "core" / "hooks")
_routing_hooks = str(REPO_ROOT / "packages" / "agent-routing" / "hooks")
for p in [_audit_hooks, _core_hooks, _routing_hooks]:
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("AI_ORCHESTRA_DIR", str(REPO_ROOT))

audit_route = load_module("audit_route", "packages/audit/hooks/audit-route.py")
audit_cli = load_module("audit_cli", "packages/audit/hooks/audit-cli.py")
audit_prompt = load_module("audit_prompt", "packages/audit/hooks/audit-prompt.py")
audit_subagent_start = load_module(
    "audit_subagent_start", "packages/audit/hooks/audit-subagent-start.py"
)
audit_subagent_end = load_module("audit_subagent_end", "packages/audit/hooks/audit-subagent-end.py")


# ---------------------------------------------------------------------------
# detect_route (from audit-route.py)
# ---------------------------------------------------------------------------


class TestDetectRoute:
    """`detect_route` のテスト。"""

    def test_bash_codex(self) -> None:
        """Bash で codex コマンドを検出した場合 bash:codex を返すことを確認する。"""
        data = {"tool_name": "Bash", "tool_input": {"command": "codex exec --model gpt-5 'hello'"}}
        route, excerpt, tool = audit_route.detect_route(data)
        assert route == "bash:codex"
        assert "codex" in excerpt
        assert tool == "Bash"

    def test_bash_codex_with_other_cli_in_prompt_body(self) -> None:
        """codex 呼び出しのプロンプト本文に 'other-cli' が含まれても bash:codex に分類されることを確認する。"""
        data = {
            "tool_name": "Bash",
            "tool_input": {"command": "codex exec --model gpt-5.5 '...other-cli...' < /dev/null"},
        }
        route, _, _ = audit_route.detect_route(data)
        assert route == "bash:codex"

    def test_bash_other(self) -> None:
        """Bash だが CLI 呼び出しでない場合は None を返すことを確認する。"""
        data = {"tool_name": "Bash", "tool_input": {"command": "ls -la"}}
        route, _, _ = audit_route.detect_route(data)
        assert route is None

    def test_bash_test_command_is_not_treated_as_route(self) -> None:
        """通常のテスト実行は route 判定せず、quality-gates 側に委譲する。"""
        data = {"tool_name": "Bash", "tool_input": {"command": "pytest -q"}}
        route, excerpt, tool = audit_route.detect_route(data)
        assert route is None
        assert excerpt == "pytest -q"
        assert tool == "Bash"

    def test_task_agent(self) -> None:
        """Task ツール呼び出しで task:<agent_type> を返すことを確認する。"""
        data = {"tool_name": "Task", "tool_input": {"subagent_type": "backend-python-dev"}}
        route, _, _ = audit_route.detect_route(data)
        assert route == "task:backend-python-dev"

    def test_agent_tool(self) -> None:
        """Agent ツール呼び出しでも task:<agent_type> を返すことを確認する。"""
        data = {"tool_name": "Agent", "tool_input": {"subagent_type": "researcher"}}
        route, _, _ = audit_route.detect_route(data)
        assert route == "task:researcher"

    def test_skill(self) -> None:
        """Skill ツール呼び出しで skill:<name> を返すことを確認する。"""
        data = {"tool_name": "Skill", "tool_input": {"skill": "commit"}}
        route, _, _ = audit_route.detect_route(data)
        assert route == "skill:commit"

    def test_unknown_tool(self) -> None:
        """未知のツールでは None を返すことを確認する。"""
        data = {"tool_name": "Read", "tool_input": {}}
        route, _, _ = audit_route.detect_route(data)
        assert route is None


# ---------------------------------------------------------------------------
# is_match (from audit-route.py)
# ---------------------------------------------------------------------------


class TestIsMatch:
    """`is_match` のテスト。"""

    def test_exact(self) -> None:
        """完全一致のケースでマッチすることを確認する。"""
        assert audit_route.is_match("codex", "codex", {})

    def test_skill_matches_via_alias(self) -> None:
        """claude-direct 予測に対し aliases に登録された skill のみマッチすることを確認する。"""
        aliases = {"claude-direct": ["skill:commit", "skill:issue-fix"]}
        assert audit_route.is_match("claude-direct", "skill:commit", aliases)
        # aliases に登録されていない skill はマッチしない
        assert not audit_route.is_match("claude-direct", "skill:unknown", aliases)

    def test_alias(self) -> None:
        """エイリアス経由でマッチすることを確認する。"""
        aliases = {"codex": ["bash:codex"]}
        assert audit_route.is_match("codex", "bash:codex", aliases)

    def test_no_match(self) -> None:
        """該当ルートなしの場合マッチしないことを確認する。"""
        assert not audit_route.is_match("codex", "other-cli", {})

    def test_empty(self) -> None:
        """片方が空文字の場合マッチしないことを確認する。"""
        assert not audit_route.is_match("", "codex", {})
        assert not audit_route.is_match("codex", "", {})


# ---------------------------------------------------------------------------
# _parse_actual_route (from audit-route.py)
# ---------------------------------------------------------------------------


class TestParseActualRoute:
    """`_parse_actual_route` のテスト。"""

    def test_with_colon(self) -> None:
        """コロン区切り文字列を tool/detail に分解できることを確認する。"""
        result = audit_route._parse_actual_route("bash:codex")
        assert result == {"tool": "bash", "detail": "codex"}

    def test_without_colon(self) -> None:
        """コロン無しの場合 detail が None になることを確認する。"""
        result = audit_route._parse_actual_route("claude-direct")
        assert result == {"tool": "claude-direct", "detail": None}


# ---------------------------------------------------------------------------
# CLI extraction (from audit-cli.py)
# ---------------------------------------------------------------------------


class TestExtractCodexPrompt:
    """`extract_codex_prompt` のテスト。"""

    def test_double_quotes(self) -> None:
        """ダブルクォートで囲まれたプロンプトを抽出できることを確認する。"""
        cmd = 'codex exec --model gpt-5 --full-auto "What is 2+2?" 2>/dev/null'
        assert audit_cli.extract_codex_prompt(cmd) == "What is 2+2?"

    def test_single_quotes(self) -> None:
        """シングルクォートで囲まれたプロンプトを抽出できることを確認する。"""
        cmd = "codex exec --model gpt-5 --full-auto 'Design a REST API' 2>/dev/null"
        assert audit_cli.extract_codex_prompt(cmd) == "Design a REST API"

    def test_no_match(self) -> None:
        """codex 呼び出しでないコマンドで None を返すことを確認する。"""
        cmd = "echo hello"
        assert audit_cli.extract_codex_prompt(cmd) is None

    def test_stdin_redirect_with_full_auto(self) -> None:
        """--full-auto + stdin 封じ付きコマンドから抽出できることを確認する。"""
        cmd = 'codex exec --model gpt-5.5 --full-auto "What is 2+2?" < /dev/null 2>/dev/null'
        assert audit_cli.extract_codex_prompt(cmd) == "What is 2+2?"

    def test_stdin_redirect_without_full_auto(self) -> None:
        """--full-auto なし + stdin 封じ付きコマンドから抽出できることを確認する。"""
        cmd = 'codex exec --model gpt-5.5 --sandbox read-only "Review this" < /dev/null 2>/dev/null'
        assert audit_cli.extract_codex_prompt(cmd) == "Review this"

    def test_stdin_redirect_nospace(self) -> None:
        """`</dev/null` （スペースなし）でも抽出できることを確認する。"""
        cmd = "codex exec --sandbox read-only 'Review this' </dev/null 2>/dev/null"
        assert audit_cli.extract_codex_prompt(cmd) == "Review this"

    def test_prompt_file_heredoc_single_quote_delimiter(self) -> None:
        """PROMPT_FILE 形式（`<<'DELIM'`）から heredoc 本文を抽出できることを確認する。"""
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            "Design a REST API for user management.\n"
            "It should support CRUD operations.\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only --full-auto "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert (
            audit_cli.extract_codex_prompt(cmd)
            == "Design a REST API for user management.\nIt should support CRUD operations."
        )

    def test_prompt_file_heredoc_double_quote_delimiter(self) -> None:
        """heredoc デリミタがダブルクォートの場合も抽出できることを確認する。"""
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            'cat > "$PROMPT_FILE" <<"TASK"\n'
            "Refactor the auth module.\n"
            "TASK\n"
            "codex exec --model gpt-5.3-codex --sandbox workspace-write "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "Refactor the auth module."

    def test_prompt_file_heredoc_indented_delimiter(self) -> None:
        """`<<-` （インデント除去付き heredoc）でも抽出できることを確認する。"""
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<-'PROMPT'\n"
            "Investigate the flaky test.\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "Investigate the flaky test."

    def test_prompt_file_heredoc_indented_delimiter_with_actual_tabs(self) -> None:
        """`<<-` で本文・終端行が実際にタブでインデントされていても抽出できることを
        確認する（bash の `<<-` は本文・終端行の先頭タブを許容し、シェル側が展開時に
        除去する。抽出結果は展開後の内容と一致すべきタブ除去済み文字列となる）。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<-'PROMPT'\n"
            "\tInvestigate the flaky test.\n"
            "\tCheck retry logic.\n"
            "\tPROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert (
            audit_cli.extract_codex_prompt(cmd) == "Investigate the flaky test.\nCheck retry logic."
        )

    def test_prompt_file_heredoc_body_line_starting_with_delimiter_word_is_not_terminator(
        self,
    ) -> None:
        """本文中にデリミタ単語で始まる行（完全一致ではない）があっても、そこで
        本文抽出が途切れずに正しい終端行まで抽出できることを確認する。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            "PROMPT_INJECTION is a security concern to keep in mind.\n"
            "Design a REST API with that in mind.\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == (
            "PROMPT_INJECTION is a security concern to keep in mind.\n"
            "Design a REST API with that in mind."
        )

    def test_prompt_file_variable_name_variant(self) -> None:
        """変数名が `PROMPT_FILE` 以外（例: `TASK_FILE`）でも抽出できることを確認する。"""
        cmd = (
            "TASK_FILE=$(mktemp)\n"
            "cat > \"$TASK_FILE\" <<'EOF'\n"
            "Implement pagination.\n"
            "EOF\n"
            "codex exec --model gpt-5.3-codex --sandbox workspace-write "
            '"$(cat "$TASK_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "Implement pagination."

    def test_prompt_file_content_is_not_truncated_by_extract_function(self) -> None:
        """`extract_codex_prompt` 自体は切り詰めを行わないことを確認する。

        切り詰めは呼び出し側（`main()`）が `_mask_secrets` 適用後に行う契約
        （マスク前に切り詰めるとシークレットパターンが境界で分断されマスク漏れを
        起こすため。詳細は `TestMainCliCallPromptFile` の回帰テスト参照）。
        """
        long_body = "A" * (audit_cli.MAX_PROMPT_CHARS + 500)
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            f"{long_body}\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        result = audit_cli.extract_codex_prompt(cmd)
        assert result == long_body

    def test_prompt_file_heredoc_body_with_indented_pseudo_delimiter_line_is_not_terminator(
        self,
    ) -> None:
        """plain heredoc（`<<'DELIM'`、dash なし）の本文中に、インデント済みの
        デリミタ単独行が偶然含まれていても、そこで本文抽出が途切れず本物の
        終端行まで抽出できることを確認する（bash は plain heredoc の終端行に
        インデントを許さないため、インデント済み行は本文として扱われるべき）。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            "Design a REST API.\n"
            "  PROMPT\n"
            "Add pagination support.\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == (
            "Design a REST API.\n  PROMPT\nAdd pagination support."
        )

    def test_prompt_file_no_heredoc_falls_back_to_none(self) -> None:
        """PROMPT_FILE 参照はあるが heredoc 本文が見つからない場合 None を返すことを確認する
        （直接埋め込みパターンにもマッチしないケース）。
        """
        cmd = 'codex exec --model gpt-5.3-codex "$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        assert audit_cli.extract_codex_prompt(cmd) is None

    def test_prompt_file_doc_example_heredoc_before_real_call_is_not_misextracted(
        self,
    ) -> None:
        """同一変数名の PROMPT_FILE 形式の例文を含む、実呼び出しより前の
        ドキュメント生成用 heredoc があっても、その例文本文を実プロンプトとして
        誤抽出しないことを確認する（is_codex / extract_model は heredoc マスク済み
        文字列で実呼び出しを検出できるのに対し、prompt 抽出だけが非対称に生
        command へ leftmost search していたことに起因する回帰）。
        """
        cmd = (
            "cat > docs.md <<'DOC'\n"
            "Example usage:\n"
            "cat > \"$PROMPT_FILE\" <<'EOF'\n"
            "Example placeholder prompt text.\n"
            "EOF\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null\n'
            "DOC\n"
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'REAL'\n"
            "Investigate the actual real bug.\n"
            "REAL\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "Investigate the actual real bug."


class TestExtractCodexPromptLiteralPathForm:
    """`"$(cat '<絶対パス>')"` / `"$(cat "<絶対パス>")"` 形式（書き出しと
    `codex exec` が別々の Bash 呼び出しになるケース）の `extract_codex_prompt` テスト。
    """

    def test_single_quoted_literal_path_reads_file_content(self, tmp_path: Path) -> None:
        """シングルクォートのリテラル絶対パスから実ファイルの内容を抽出できることを確認する。"""
        prompt_file = tmp_path / "codex-prompt.AbC123"
        prompt_file.write_text("Design a REST API for user management.", encoding="utf-8")
        cmd = (
            "codex exec --model gpt-5.3-codex --sandbox workspace-write "
            f"\"$(cat '{prompt_file}')\" < /dev/null 2>/dev/null"
        )
        assert audit_cli.extract_codex_prompt(cmd) == "Design a REST API for user management."

    def test_double_quoted_literal_path_reads_file_content(self, tmp_path: Path) -> None:
        """ダブルクォートのリテラル絶対パス（`$` やバッククォートを含まない）から
        実ファイルの内容を抽出できることを確認する。
        """
        prompt_file = tmp_path / "codex-prompt.XyZ789"
        prompt_file.write_text("Refactor the auth module.", encoding="utf-8")
        cmd = (
            "codex exec --model gpt-5.3-codex --sandbox workspace-write "
            f'"$(cat "{prompt_file}")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "Refactor the auth module."

    def test_missing_file_returns_none_not_command_substitution_string(
        self, tmp_path: Path
    ) -> None:
        """ファイルが存在しない場合、`$(cat ...)` という文字列そのものを prompt として
        記録せず None を返すことを確認する（legacy の引用符ベース抽出への
        フォールバックが起きないことの回帰テスト）。
        """
        missing_path = tmp_path / "codex-prompt.does-not-exist"
        cmd = (
            "codex exec --model gpt-5.3-codex --sandbox workspace-write "
            f"\"$(cat '{missing_path}')\" < /dev/null 2>/dev/null"
        )
        result = audit_cli.extract_codex_prompt(cmd)
        assert result is None
        assert result != f"$(cat '{missing_path}')"

    def test_symlink_target_is_rejected(self, tmp_path: Path) -> None:
        """symlink 経由のパスは None を返すことを確認する（symlink 経由での任意ファイル
        読み取りを防ぐガードの回帰テスト）。
        """
        real_file = tmp_path / "real-secret.txt"
        real_file.write_text("should not be read", encoding="utf-8")
        symlink_path = tmp_path / "codex-prompt.symlink"
        symlink_path.symlink_to(real_file)
        cmd = (
            "codex exec --model gpt-5.3-codex --sandbox workspace-write "
            f"\"$(cat '{symlink_path}')\" < /dev/null 2>/dev/null"
        )
        assert audit_cli.extract_codex_prompt(cmd) is None

    def test_wrong_basename_prefix_is_rejected(self, tmp_path: Path) -> None:
        """basename が `codex-prompt.` で始まらないファイルは None を返すことを確認する。"""
        prompt_file = tmp_path / "not-a-prompt-file.txt"
        prompt_file.write_text("Implement pagination.", encoding="utf-8")
        cmd = (
            "codex exec --model gpt-5.3-codex --sandbox workspace-write "
            f"\"$(cat '{prompt_file}')\" < /dev/null 2>/dev/null"
        )
        assert audit_cli.extract_codex_prompt(cmd) is None

    def test_file_exceeding_size_limit_is_rejected(self, tmp_path: Path) -> None:
        """サイズが上限（`CODEX_PROMPT_FILE_MAX_BYTES`）を超えるファイルは None を返すことを確認する。"""
        prompt_file = tmp_path / "codex-prompt.too-big"
        prompt_file.write_text("A" * (audit_cli.CODEX_PROMPT_FILE_MAX_BYTES + 1), encoding="utf-8")
        cmd = (
            "codex exec --model gpt-5.3-codex --sandbox workspace-write "
            f"\"$(cat '{prompt_file}')\" < /dev/null 2>/dev/null"
        )
        assert audit_cli.extract_codex_prompt(cmd) is None

    def test_relative_path_is_rejected(self) -> None:
        """絶対パスでないリテラルパスは None を返すことを確認する。"""
        cmd = (
            "codex exec --model gpt-5.3-codex --sandbox workspace-write "
            "\"$(cat 'codex-prompt.relative')\" < /dev/null 2>/dev/null"
        )
        assert audit_cli.extract_codex_prompt(cmd) is None

    def test_variable_form_still_takes_precedence_and_still_works(self) -> None:
        """既存の `"$VAR"` 形式（同一 Bash 呼び出し内の heredoc）が、新設したリテラル
        パス判定の追加によって壊れていないことを確認する（回帰テスト）。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            "Design a REST API.\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "Design a REST API."


class TestCodexExecDetectionPromptFile:
    """PROMPT_FILE 形式（改行を挟んだ複数行コマンド）での `codex exec` 検出テスト。"""

    def test_codex_exec_re_matches_after_heredoc(self) -> None:
        """heredoc ブロックの後、改行を挟んだ `codex exec` 呼び出しも検出できることを確認する。"""
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            "Design a REST API\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only --full-auto "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.CODEX_EXEC_RE.search(cmd) is not None


class TestMaskHeredocBodies:
    """`_mask_heredoc_bodies` / heredoc 本文誤検知防止のテスト。"""

    def test_codex_exec_inside_unrelated_heredoc_body_is_not_detected_as_invocation(
        self,
    ) -> None:
        """heredoc 本文（ドキュメント生成コマンド等）に `codex exec` の例文が含まれても、
        実際の呼び出しとして誤検知しないことを確認する
        （マスクなしの生 command に対しては誤検知することを対比として確認する）。
        """
        cmd = (
            "cat > codex-delegation.md <<'DOC'\n"
            "Example:\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"question" < /dev/null 2>/dev/null\n'
            "DOC\n"
            "git add codex-delegation.md"
        )
        # 対比: マスクしない生の command には誤って複数行マッチしてしまう
        assert audit_cli.CODEX_EXEC_RE.search(cmd) is not None
        # 本修正: heredoc 本文をマスクした文字列では検出されない
        masked = audit_cli._mask_heredoc_bodies(cmd)
        assert audit_cli.CODEX_EXEC_RE.search(masked) is None

    def test_symbol_delimiter_heredoc_body_is_masked(self) -> None:
        """記号を含む heredoc delimiter（例: `DOC-EXAMPLE`）でも本文が正しく
        マスクされることを確認する（delimiter を `\\w+` に限定していたための
        マスク失敗の回帰）。
        """
        cmd = (
            "cat > codex-delegation.md <<'DOC-EXAMPLE'\n"
            "Example:\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"question" < /dev/null 2>/dev/null\n'
            "DOC-EXAMPLE\n"
            "git add codex-delegation.md"
        )
        assert audit_cli.CODEX_EXEC_RE.search(cmd) is not None
        masked = audit_cli._mask_heredoc_bodies(cmd)
        assert audit_cli.CODEX_EXEC_RE.search(masked) is None

    def test_main_does_not_record_cli_call_for_doc_writing_command(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ドキュメント生成コマンド（heredoc 本文に codex exec の例文を含む）を
        `main()` に通しても、無関係な `cli_call` イベントが記録されないことを確認する。
        """
        project_dir = tmp_path
        (project_dir / ".claude").mkdir()

        command = (
            "cat > codex-delegation.md <<'DOC'\n"
            "Example:\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"question" < /dev/null 2>/dev/null\n'
            "DOC\n"
            "git add codex-delegation.md"
        )
        data = {
            "session_id": "s1",
            "cwd": str(project_dir),
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "tool_response": {"stdout": "ok", "exit_code": 0, "duration_ms": 100},
        }
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))

        captured: dict = {}

        def fake_emit_event(event_type: str, payload: dict, **kwargs: object) -> dict:
            captured["called"] = True
            return payload

        monkeypatch.setattr(audit_cli, "emit_event", fake_emit_event)

        audit_cli.main()

        assert "called" not in captured

    def test_indented_pseudo_delimiter_line_does_not_end_plain_heredoc_early(
        self,
    ) -> None:
        """plain heredoc（dash なし）の本文中にインデント済みのデリミタ単独行が
        含まれていても、そこでマスクが早期終了せず、直後に続く実際の `codex exec`
        呼び出し例（heredoc 本文の一部）が誤ってマスク範囲外に漏れないことを確認する
        （早期終了すると、本来 heredoc 本文内にあるはずの `codex exec` 行がマスク
        されない生文字列として残り、`CODEX_EXEC_RE` が誤検知してしまう）。
        """
        cmd = (
            "cat > codex-delegation.md <<'DOC'\n"
            "Example:\n"
            "  DOC\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"question" < /dev/null 2>/dev/null\n'
            "DOC\n"
            "git add codex-delegation.md"
        )
        masked = audit_cli._mask_heredoc_bodies(cmd)
        assert audit_cli.CODEX_EXEC_RE.search(masked) is None

    def test_main_does_not_record_cli_call_when_doc_body_has_indented_pseudo_delimiter(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """上記シナリオを `main()` レベルでも確認する（誤って `cli_call` が記録
        されないこと）。
        """
        project_dir = tmp_path
        (project_dir / ".claude").mkdir()

        command = (
            "cat > codex-delegation.md <<'DOC'\n"
            "Example:\n"
            "  DOC\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"question" < /dev/null 2>/dev/null\n'
            "DOC\n"
            "git add codex-delegation.md"
        )
        data = {
            "session_id": "s1",
            "cwd": str(project_dir),
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "tool_response": {"stdout": "ok", "exit_code": 0, "duration_ms": 100},
        }
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))

        captured: dict = {}

        def fake_emit_event(event_type: str, payload: dict, **kwargs: object) -> dict:
            captured["called"] = True
            return payload

        monkeypatch.setattr(audit_cli, "emit_event", fake_emit_event)

        audit_cli.main()

        assert "called" not in captured


class TestExtractModel:
    """`extract_model` のテスト。"""

    def test_codex_model(self) -> None:
        """codex の --model フラグからモデル名を抽出できることを確認する。"""
        cmd = "codex exec --model gpt-5.3-codex --full-auto 'hello'"
        assert audit_cli.extract_model(cmd) == "gpt-5.3-codex"


class TestClassifyError:
    """`_classify_error` のテスト。"""

    def test_success(self) -> None:
        """exit_code=0 では None を返すことを確認する。"""
        assert audit_cli._classify_error(0, "") is None

    def test_timeout(self) -> None:
        """'timed out' を含む出力で timeout を返すことを確認する。"""
        assert audit_cli._classify_error(1, "Command timed out") == "timeout"

    def test_auth(self) -> None:
        """'Unauthorized' を含む出力で auth を返すことを確認する。"""
        assert audit_cli._classify_error(1, "Unauthorized access") == "auth"

    def test_rate_limit(self) -> None:
        """'429' を含む出力で rate_limit を返すことを確認する。"""
        assert audit_cli._classify_error(1, "429 Too Many Requests") == "rate_limit"

    def test_not_found(self) -> None:
        """'command not found' を含む出力で not_found を返すことを確認する。"""
        assert audit_cli._classify_error(127, "command not found") == "not_found"

    def test_unknown(self) -> None:
        """該当パターンに一致しない場合 unknown を返すことを確認する。"""
        assert audit_cli._classify_error(1, "something else broke") == "unknown"


# ---------------------------------------------------------------------------
# select_expected_route (from audit-prompt.py)
# ---------------------------------------------------------------------------


class TestSelectExpectedRoute:
    """`select_expected_route` のテスト。"""

    def test_default_route(self) -> None:
        """ルール非マッチ時はデフォルトルートが返ることを確認する。"""
        route, rule = audit_prompt.select_expected_route(
            "hello world",
            {},
            {"default_route": "claude-direct", "rules": []},
        )
        assert route == "claude-direct"
        assert rule is None

    def test_keyword_match(self) -> None:
        """キーワードルールに一致した場合、該当ルートとルール ID が返ることを確認する。"""
        policy = {
            "default_route": "claude-direct",
            "rules": [
                {
                    "id": "r1",
                    "keywords_any": ["optimize"],
                    "expected_route": "codex",
                    "priority": 1,
                }
            ],
        }
        route, rule = audit_prompt.select_expected_route("please optimize this query", {}, policy)
        assert route == "codex"
        assert rule == "r1"

    def test_agent_prediction_uses_request_sentences_only(self) -> None:
        """agent-router と同じく、依頼の文だけでエージェントを予測する（ADR-20261029-062）。"""
        config = {"agents": {"tester": {"tool": "codex"}}}
        policy = {"default_route": "claude-direct", "rules": []}

        route, rule = audit_prompt.select_expected_route("単体テストを追加しました", config, policy)
        assert (route, rule) == ("claude-direct", None)

        route, rule = audit_prompt.select_expected_route(
            "単体テストを追加してください", config, policy
        )
        assert (route, rule) == ("codex", "agent:tester")


# ---------------------------------------------------------------------------
# main (from audit-route.py) — policy/config aliases の union 統合テスト
# ---------------------------------------------------------------------------


class TestMainAliasUnion:
    """`main()` を通した alias union の統合テスト。"""

    def test_policy_and_config_claude_direct_aliases_are_unioned(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """policy 側の claude-direct aliases が config 側（build_aliases）の
        task:<agent> 群を握りつぶさず union されることを確認する。
        """
        project_dir = tmp_path
        (project_dir / ".claude").mkdir()

        # policy 側に claude-direct の skill エイリアスのみを定義する
        # （code-reviewer の task alias は含まない = config 側からのみ得られる）
        config_dir = project_dir / ".claude" / "config" / "audit"
        config_dir.mkdir(parents=True)
        policy = {
            "version": 3,
            "default_route": "claude-direct",
            "helper_routes": [],
            "rules": [],
            "aliases": {"claude-direct": ["skill:custom-skill"]},
        }
        (config_dir / "delegation-policy.json").write_text(json.dumps(policy), encoding="utf-8")

        # trace state: expected_route=claude-direct（code-reviewer の tool は
        # cli-tools.yaml 上 claude-direct なので task:code-reviewer は config 側の
        # build_aliases() でのみ生成される）
        state_dir = project_dir / ".claude" / "state"
        state_dir.mkdir(parents=True)
        (state_dir / "audit-trace.json").write_text(
            json.dumps({"tid": "t1", "session_id": "s1", "expected_route": "claude-direct"}),
            encoding="utf-8",
        )

        data = {
            "session_id": "s1",
            "cwd": str(project_dir),
            "tool_name": "Task",
            "tool_input": {"subagent_type": "code-reviewer"},
        }
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))

        captured: dict = {}

        def fake_emit_event(event_type: str, payload: dict, **kwargs: object) -> dict:
            captured["type"] = event_type
            captured["payload"] = payload
            return payload

        monkeypatch.setattr(audit_route, "emit_event", fake_emit_event)

        audit_route.main()

        assert captured["type"] == "route_decision"
        # union されていれば task:code-reviewer 経由でマッチする
        assert captured["payload"]["matched"] is True
        assert captured["payload"]["actual"] == {"tool": "task", "detail": "code-reviewer"}


# ---------------------------------------------------------------------------
# main (from audit-cli.py) — PROMPT_FILE 形式の cli_call 記録統合テスト
# ---------------------------------------------------------------------------


class TestMainCliCallPromptFile:
    """`audit_cli.main()` を通した PROMPT_FILE 形式の `cli_call` 記録テスト。"""

    def test_prompt_file_command_records_real_prompt_and_masks_secrets(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """PROMPT_FILE 形式の codex exec 呼び出しで、`cli_call.prompt` に heredoc 本文
        （機密情報はマスク済み）が記録されることを確認する
        （`$(cat` 等の断片が記録される旧不具合の回帰確認）。
        """
        project_dir = tmp_path
        (project_dir / ".claude").mkdir()

        command = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            "Design a REST API. Use api_key=sk-abcdefghijklmnopqrstuvwx for testing.\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only --full-auto "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        data = {
            "session_id": "s1",
            "cwd": str(project_dir),
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "tool_response": {"stdout": "ok", "exit_code": 0, "duration_ms": 1200},
        }
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))

        captured: dict = {}

        def fake_emit_event(event_type: str, payload: dict, **kwargs: object) -> dict:
            captured["type"] = event_type
            captured["payload"] = payload
            return payload

        monkeypatch.setattr(audit_cli, "emit_event", fake_emit_event)

        audit_cli.main()

        assert captured["type"] == "cli_call"
        prompt = captured["payload"]["prompt"]
        assert prompt.startswith("Design a REST API.")
        assert "sk-abcdefghijklmnopqrstuvwx" not in prompt
        assert "[REDACTED]" in prompt
        assert "$(cat" not in prompt
        assert captured["payload"]["tool"] == "codex"
        assert captured["payload"]["model"] == "gpt-5.3-codex"

    def test_model_from_unrelated_doc_heredoc_body_is_not_recorded_as_real_model(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """同一コマンド内に、ドキュメント生成用 heredoc 本文（例文に `--model` を
        含む）と実際の PROMPT_FILE 形式 `codex exec` 呼び出しが両方存在する場合、
        `cli_call.model` に本文中の例文モデル名が誤記録されないことを確認する
        （model 抽出は heredoc マスク済み文字列に対して行う契約の回帰テスト）。
        """
        project_dir = tmp_path
        (project_dir / ".claude").mkdir()

        command = (
            "cat > codex-delegation.md <<'DOC'\n"
            "Example:\n"
            "codex exec --model example-doc-model --sandbox read-only "
            '"question" < /dev/null 2>/dev/null\n'
            "DOC\n"
            "git add codex-delegation.md\n"
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            "Real task prompt.\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        data = {
            "session_id": "s1",
            "cwd": str(project_dir),
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "tool_response": {"stdout": "ok", "exit_code": 0, "duration_ms": 1200},
        }
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))

        captured: dict = {}

        def fake_emit_event(event_type: str, payload: dict, **kwargs: object) -> dict:
            captured["type"] = event_type
            captured["payload"] = payload
            return payload

        monkeypatch.setattr(audit_cli, "emit_event", fake_emit_event)

        audit_cli.main()

        assert captured["type"] == "cli_call"
        assert captured["payload"]["prompt"] == "Real task prompt."
        assert captured["payload"]["model"] == "gpt-5.3-codex"

    def test_prompt_truncation_does_not_leak_secret_crossing_max_chars_boundary(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`MAX_PROMPT_CHARS` の境界をまたぐシークレットが、切り詰め後も
        マスクされたまま残ることを確認する（マスク→切り詰めの順序を守っている
        ことの回帰テスト。切り詰め→マスクの順序だと固定長パターンが境界で
        分断され、マスク漏れした断片が残ってしまう）。
        """
        project_dir = tmp_path
        (project_dir / ".claude").mkdir()

        # ghp_ パターンは `\b`（単語境界）を要求するため、シークレットの前後に
        # 非単語文字（スペース）を置く。prefix は MAX_PROMPT_CHARS の 30 文字手前
        # で終わるようにし、シークレット（40 文字）が境界を 10 文字分またぐように
        # する（切り詰め→マスクの順序だとここで分断され検知漏れする）。
        secret = "ghp_" + "a" * 36
        prefix = "A" * (audit_cli.MAX_PROMPT_CHARS - 31) + " "
        suffix = " " + "C" * 200
        body = f"{prefix}{secret}{suffix}"

        command = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            f"{body}\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        data = {
            "session_id": "s1",
            "cwd": str(project_dir),
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "tool_response": {"stdout": "ok", "exit_code": 0, "duration_ms": 1200},
        }
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))

        captured: dict = {}

        def fake_emit_event(event_type: str, payload: dict, **kwargs: object) -> dict:
            captured["type"] = event_type
            captured["payload"] = payload
            return payload

        monkeypatch.setattr(audit_cli, "emit_event", fake_emit_event)

        audit_cli.main()

        prompt = captured["payload"]["prompt"]
        assert secret not in prompt
        assert "ghp_" not in prompt
        assert "[REDACTED]" in prompt

    def test_main_truncates_long_prompt_after_masking(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`main()` が長い prompt をマスク後に上限文字数へ切り詰めることを確認する
        （切り詰め自体の責務が `extract_codex_prompt` から `main()` に移った
        ことの回帰テスト）。
        """
        project_dir = tmp_path
        (project_dir / ".claude").mkdir()

        long_body = "A" * (audit_cli.MAX_PROMPT_CHARS + 500)
        command = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            f"{long_body}\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        data = {
            "session_id": "s1",
            "cwd": str(project_dir),
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "tool_response": {"stdout": "ok", "exit_code": 0, "duration_ms": 1200},
        }
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))

        captured: dict = {}

        def fake_emit_event(event_type: str, payload: dict, **kwargs: object) -> dict:
            captured["type"] = event_type
            captured["payload"] = payload
            return payload

        monkeypatch.setattr(audit_cli, "emit_event", fake_emit_event)

        audit_cli.main()

        prompt = captured["payload"]["prompt"]
        assert len(prompt) == audit_cli.MAX_PROMPT_CHARS + len("...[truncated]")
        assert prompt.endswith("...[truncated]")

    def test_literal_path_command_records_real_prompt_and_masks_secrets(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """書き出しと `codex exec` が別々の Bash 呼び出しになるリテラルパス形式
        （`"$(cat '<絶対パス>')"`）でも、`cli_call.prompt` に実ファイルの内容
        （機密情報はマスク済み）が記録されることを確認する（この Bash 呼び出しの
        コマンド文字列には heredoc 書き込みが含まれない点が PROMPT_FILE 形式との
        違い）。
        """
        project_dir = tmp_path
        (project_dir / ".claude").mkdir()

        prompt_file = tmp_path / "codex-prompt.AbC123"
        prompt_file.write_text(
            "Design a REST API. Use api_key=sk-abcdefghijklmnopqrstuvwx for testing.",
            encoding="utf-8",
        )

        command = (
            "codex exec --model gpt-5.3-codex --sandbox workspace-write "
            f"\"$(cat '{prompt_file}')\" < /dev/null 2>/dev/null"
        )
        data = {
            "session_id": "s1",
            "cwd": str(project_dir),
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "tool_response": {"stdout": "ok", "exit_code": 0, "duration_ms": 1200},
        }
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))

        captured: dict = {}

        def fake_emit_event(event_type: str, payload: dict, **kwargs: object) -> dict:
            captured["type"] = event_type
            captured["payload"] = payload
            return payload

        monkeypatch.setattr(audit_cli, "emit_event", fake_emit_event)

        audit_cli.main()

        assert captured["type"] == "cli_call"
        prompt = captured["payload"]["prompt"]
        assert prompt.startswith("Design a REST API.")
        assert "sk-abcdefghijklmnopqrstuvwx" not in prompt
        assert "[REDACTED]" in prompt
        assert "$(cat" not in prompt
        assert captured["payload"]["tool"] == "codex"
        assert captured["payload"]["model"] == "gpt-5.3-codex"


# ---------------------------------------------------------------------------
# PR #325 レビュー指摘の回帰テスト
# ---------------------------------------------------------------------------


class TestExtractCodexPromptCommandSegmentRestriction:
    """`extract_codex_prompt` の抽出範囲をコマンド区間に限定するテスト。"""

    def test_prompt_file_arg_search_is_restricted_to_detected_codex_exec_segment(
        self,
    ) -> None:
        """検出済み codex exec 呼び出しの後に続く、無関係な後続コマンドの
        quoted な `$(cat "$VAR")` を実際の prompt として誤抽出しないことを
        確認する（実際には Codex へ送っていない内容を監査ログへ永続化する
        回帰）。
        """
        cmd = (
            'codex exec --model gpt-5.3-codex --full-auto "safe prompt" '
            "< /dev/null 2>/dev/null\n"
            'echo leftover "$(cat "$PRIVATE_FILE")"'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "safe prompt"

    def test_symbol_heredoc_delimiter_is_supported(self) -> None:
        """記号を含む有効な heredoc delimiter（例: `PROMPT-END`）でも本文抽出
        できることを確認する（delimiter を `\\w+` に限定していたための抽出
        失敗の回帰）。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT-END'\n"
            "Refactor the module.\n"
            "PROMPT-END\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "Refactor the module."

    def test_heredoc_operator_before_redirect_target_is_supported(self) -> None:
        """`cat <<'DELIM' > "$VAR"` のようにリダイレクトが heredoc 演算子より
        後にある順序でも本文抽出できることを確認する（リダイレクトが `<<` の
        前にある順序しか認識していなかったための抽出失敗の回帰）。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat <<'PROMPT' > \"$PROMPT_FILE\"\n"
            "Design a REST API.\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "Design a REST API."

    def test_heredoc_body_leading_and_trailing_horizontal_whitespace_is_preserved(
        self,
    ) -> None:
        """heredoc 本文の先頭・末尾の水平空白（スペース）が保持されることを
        確認する（`$(cat ...)` は末尾改行のみを除去するため、`.strip()` で
        意味のある空白まで削除していた回帰）。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            "  Keep leading spaces  \n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "  Keep leading spaces  "

    def test_trailing_whitespace_after_delimiter_does_not_end_heredoc_early(
        self,
    ) -> None:
        """本文中に `PROMPT `（delimiter + 末尾空白）の行があっても、そこで
        本文抽出が終端しないことを確認する（bash の plain heredoc 終端は
        delimiter 行の完全一致のみで、末尾空白を許容しない）。

        delimiter は quoted（`<<'PROMPT'`）を使う。unquoted delimiter は
        本文抽出の対象外になったため（`TestUnquotedHeredocDelimiter` 参照）。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'PROMPT'\n"
            "PROMPT \n"
            "second line\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "PROMPT \nsecond line"


class TestUnquotedHeredocDelimiter:
    """unquoted heredoc delimiter（`<<DELIM`）からの本文抽出拒否のテスト。

    bash は unquoted delimiter の場合、変数展開・command substitution を
    ファイル書き込み前に実行する。生の本文を記録すると実際に送信された
    内容と監査ログが乖離するため、抽出自体を拒否し安全側（`None`）へ倒す。
    """

    def test_unquoted_delimiter_prompt_is_not_extracted(self) -> None:
        """delimiter が unquoted（`<<PROMPT`）の場合、prompt を抽出しないことを
        確認する（展開後の内容を安全に再現できないための回帰）。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            'cat > "$PROMPT_FILE" <<PROMPT\n'
            "Hello $NAME\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) is None

    def test_double_quoted_delimiter_is_still_extracted(self) -> None:
        """delimiter が quoted（`<<"DELIM"`）であれば従来どおり抽出されることを
        確認する（unquoted のみを拒否対象とし、quoted は退行させない）。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            'cat > "$PROMPT_FILE" <<"PROMPT"\n'
            "Hello world\n"
            "PROMPT\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "Hello world"


class TestHeredocOpenerTrailingShellSyntax:
    """heredoc opener 行に後続シェル構文（コメント・リスト演算子）がある場合の
    回帰テスト。
    """

    def test_trailing_comment_after_opener_is_recognized(self) -> None:
        """`cat > "$PROMPT_FILE" <<'EOF' # comment` でもブロックを認識し、
        prompt を抽出できることを確認する。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "cat > \"$PROMPT_FILE\" <<'EOF' # comment\n"
            "Hello world\n"
            "EOF\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) == "Hello world"


class TestHereStringNotMaskedAsHeredoc:
    """here-string（`<<<word`）を heredoc として誤マスクしないことのテスト。"""

    def test_here_string_opener_is_not_detected_as_heredoc(self) -> None:
        """`<<<word` の 2 文字目以降が `<<word` として誤マッチしないことを
        確認する（`_HEREDOC_OPEN_RE` の直接ユニットテスト）。
        """
        assert audit_cli._HEREDOC_OPEN_RE.search("cat <<<true") is None

    def test_here_string_does_not_mask_subsequent_codex_exec_call(self) -> None:
        """`cat <<<true` の後に実際の `codex exec` 呼び出し、さらに同じ単語
        （`true`）の単独行が続いても、その範囲が heredoc 本文として誤って
        マスクされず、`codex exec` 呼び出しが検出・記録されることを確認する。
        """
        cmd = 'cat <<<true\ncodex exec --full-auto "real prompt" < /dev/null 2>/dev/null\ntrue'
        detection_command = audit_cli._detection_command(cmd)
        assert audit_cli.CODEX_EXEC_RE.search(detection_command) is not None
        assert audit_cli.extract_codex_prompt(cmd) == "real prompt"


class TestHeredocProducerMustBeCat:
    """heredoc producer が `cat` であることを要求するテスト。"""

    def test_non_cat_producer_prompt_is_not_extracted(self) -> None:
        """producer が `sed` 等の変換コマンドの場合、heredoc ソースの本文を
        prompt として抽出しないことを確認する（Codex へ実際に渡るのは変換後の
        内容であり、heredoc ソースとは異なるため）。
        """
        cmd = (
            "PROMPT_FILE=$(mktemp)\n"
            "sed 's/unsafe/safe/g' > \"$PROMPT_FILE\" <<'EOF'\n"
            "unsafe prompt\n"
            "EOF\n"
            "codex exec --model gpt-5.3-codex --sandbox read-only "
            '"$(cat "$PROMPT_FILE")" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_codex_prompt(cmd) is None


class TestExtractModelCommandSegmentRestriction:
    """`extract_model` の抽出範囲をコマンド区間に限定するテスト。"""

    def test_model_extraction_ignores_earlier_unrelated_model_flag(self) -> None:
        """検出済み codex exec より前の行にある無関係な `--model` フラグを
        誤って抽出しないことを確認する（command 全体で最初の `--model` を
        拾ってしまう回帰）。
        """
        cmd = (
            "echo --model setup-value\n"
            'codex exec --model real --full-auto "prompt" < /dev/null 2>/dev/null'
        )
        assert audit_cli.extract_model(cmd) == "real"


class TestMaskQuotedNewlines:
    """引用符内の実改行マスク（`_mask_quoted_newlines`）のテスト。"""

    def test_multiline_quoted_string_is_not_detected_as_codex_invocation(self) -> None:
        """複数行にまたがる quoted string（例: `printf` に渡す引数）の内部に
        偶然 `codex exec` の文字列が含まれても、実行呼び出しとして誤検知
        しないことを確認する（`re.MULTILINE` の `^` が quoted string 内の
        実改行の直後に誤って一致する回帰）。
        """
        cmd = (
            "printf '%s\\n' 'Example:\ncodex exec --full-auto \"not run\" < /dev/null 2>/dev/null'"
        )
        # 対比: マスクしない生の command には誤って複数行マッチしてしまう
        assert audit_cli.CODEX_EXEC_RE.search(cmd) is not None
        masked = audit_cli._detection_command(cmd)
        assert audit_cli.CODEX_EXEC_RE.search(masked) is None

    def test_main_does_not_record_cli_call_for_multiline_quoted_string(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """上記シナリオを `main()` レベルでも確認する（無関係な `cli_call` が
        記録されないこと）。
        """
        project_dir = tmp_path
        (project_dir / ".claude").mkdir()

        command = (
            "printf '%s\\n' 'Example:\ncodex exec --full-auto \"not run\" < /dev/null 2>/dev/null'"
        )
        data = {
            "session_id": "s1",
            "cwd": str(project_dir),
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "tool_response": {"stdout": "ok", "exit_code": 0, "duration_ms": 100},
        }
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))

        captured: dict = {}

        def fake_emit_event(event_type: str, payload: dict, **kwargs: object) -> dict:
            captured["called"] = True
            return payload

        monkeypatch.setattr(audit_cli, "emit_event", fake_emit_event)

        audit_cli.main()

        assert "called" not in captured


class TestMaskHeredocBodiesPerformance:
    """`_mask_heredoc_bodies` の計算量に関する回帰テスト。"""

    def test_many_unterminated_heredoc_openers_does_not_cause_quadratic_slowdown(
        self,
    ) -> None:
        """終端のない heredoc opener を多数連結した入力でも、二次時間化せず
        短時間で完了することを確認する（遅延 DOTALL 正規表現による O(n^2) 化の
        回帰。旧実装では約45KBの入力で約0.84秒かかっていた）。
        """
        chunk = "cat <<'EOF'\nx\n"
        command = chunk * 8000  # 約 112KB。終端されないため実質 1 ブロックとして消費される
        start = time.monotonic()
        audit_cli._mask_heredoc_bodies(command)
        elapsed = time.monotonic() - start
        assert elapsed < 1.0


# ---------------------------------------------------------------------------
# 入力種別・起動元スキル・内部エージェントの終了（audit-prompt / audit-route /
# audit-subagent-start / audit-subagent-end）
# ---------------------------------------------------------------------------


def _make_project(tmp_path: Path) -> Path:
    (tmp_path / ".claude" / "state").mkdir(parents=True)
    return tmp_path


def _write_trace(project: Path, trace: dict) -> None:
    (project / ".claude" / "state" / "audit-trace.json").write_text(
        json.dumps(trace), encoding="utf-8"
    )


def _read_trace(project: Path) -> dict:
    return json.loads(
        (project / ".claude" / "state" / "audit-trace.json").read_text(encoding="utf-8")
    )


def _run_main(
    module: object, data: dict, monkeypatch: pytest.MonkeyPatch
) -> list[tuple[str, dict, dict]]:
    """hook の main() を実行し、emit_event に渡されたイベントを返す。"""
    events: list[tuple[str, dict, dict]] = []

    def fake_emit_event(event_type: str, payload: dict, **kwargs: object) -> dict:
        events.append((event_type, payload, kwargs))
        return payload

    monkeypatch.setattr(module, "emit_event", fake_emit_event)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
    module.main()
    return events


class TestClassifyPrompt:
    """`classify_prompt` のテスト。"""

    @pytest.mark.parametrize(
        "prompt",
        [
            "<task-notification>\n<task-id>x</task-id>\n</task-notification>",
            '<agent-message from="a1">\n[Subagent hand-back] plan を立てて',
        ],
    )
    def test_harness_prompt(self, prompt: str) -> None:
        assert audit_prompt.classify_prompt(prompt) == ("harness", "")

    @pytest.mark.parametrize(
        ("prompt", "name"),
        [
            ("/review security", "review"),
            ("/codex:rescue 直して", "codex:rescue"),
            ("  /goal\n", "goal"),
        ],
    )
    def test_slash_command(self, prompt: str, name: str) -> None:
        assert audit_prompt.classify_prompt(prompt) == ("slash", name)

    @pytest.mark.parametrize(
        "prompt",
        ["テストを書いて", "/Users/yoshihiko/foo.py を見て", "/ だけ"],
    )
    def test_human_prompt(self, prompt: str) -> None:
        assert audit_prompt.classify_prompt(prompt) == ("human", "")


class TestPromptSecretMasking:
    """`audit_prompt.main()` が監査ログに機密情報を残さないことのテスト。"""

    def test_main_masks_unterminated_pem_before_normalizing_newlines(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        begin = "-----BEGIN " + "PRIVATE " + "KEY-----"
        data = {
            "session_id": "s1",
            "cwd": str(project),
            "prompt": begin + "\nMIIBogIBAAJ\nc29tZS1mYWtl",
        }

        events = _run_main(audit_prompt, data, monkeypatch)

        assert events[0][0] == "prompt"
        excerpt = events[0][1]["user_input_excerpt"]
        assert begin not in excerpt
        assert "MIIBogIBAAJ" not in excerpt
        assert "c29tZS1mYWtl" not in excerpt
        assert excerpt == "[REDACTED]"


class TestPromptInputKind:
    """`audit_prompt.main()` が入力種別を記録し、非ユーザー入力でキーワード予測をしないことのテスト。"""

    def test_harness_prompt_carries_over_route_and_skill_of_same_session(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        _write_trace(
            project, {"tid": "t0", "session_id": "s1", "expected_route": "codex", "skill": "review"}
        )
        data = {
            "session_id": "s1",
            "cwd": str(project),
            "prompt": "<task-notification>\n<summary>調査が完了。次の plan を立てて</summary>",
        }

        events = _run_main(audit_prompt, data, monkeypatch)

        assert events[0][0] == "prompt"
        payload = events[0][1]
        assert payload["input_kind"] == "harness"
        assert payload["expected_route"] == "codex"
        assert payload["matched_rule"] is None
        trace = _read_trace(project)
        assert trace["skill"] == "review"
        assert trace["tid"] != "t0"

    def test_harness_prompt_of_other_session_uses_default_route(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        _write_trace(
            project, {"tid": "t0", "session_id": "s0", "expected_route": "codex", "skill": "review"}
        )
        data = {
            "session_id": "s1",
            "cwd": str(project),
            "prompt": '<agent-message from="a1">\n[Subagent hand-back] plan を立てて',
        }

        events = _run_main(audit_prompt, data, monkeypatch)

        assert events[0][1]["expected_route"] == "claude-direct"
        assert _read_trace(project)["skill"] == ""

    def test_slash_prompt_records_skill(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        data = {"session_id": "s1", "cwd": str(project), "prompt": "/review security"}

        events = _run_main(audit_prompt, data, monkeypatch)

        assert events[0][1]["input_kind"] == "slash"
        assert _read_trace(project)["skill"] == "review"

    def test_human_prompt_clears_previous_skill(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        _write_trace(
            project,
            {"tid": "t0", "session_id": "s1", "expected_route": "codex", "skill": "review"},
        )
        data = {"session_id": "s1", "cwd": str(project), "prompt": "README を直して"}

        events = _run_main(audit_prompt, data, monkeypatch)

        assert events[0][1]["input_kind"] == "human"
        assert _read_trace(project)["skill"] == ""


class TestRouteSkillUpdatesTrace:
    """Skill ツールの実行で trace の skill が更新されることのテスト。"""

    def test_skill_tool_sets_skill_of_same_session(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        _write_trace(
            project,
            {"tid": "t1", "session_id": "s1", "expected_route": "claude-direct", "skill": ""},
        )
        data = {
            "session_id": "s1",
            "cwd": str(project),
            "tool_name": "Skill",
            "tool_input": {"skill": "review"},
        }

        _run_main(audit_route, data, monkeypatch)

        trace = _read_trace(project)
        assert trace["skill"] == "review"
        assert trace["tid"] == "t1"

    def test_skill_tool_does_not_touch_trace_of_other_session(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        _write_trace(
            project,
            {"tid": "t1", "session_id": "s0", "expected_route": "claude-direct", "skill": ""},
        )
        data = {
            "session_id": "s1",
            "cwd": str(project),
            "tool_name": "Skill",
            "tool_input": {"skill": "review"},
        }

        _run_main(audit_route, data, monkeypatch)

        assert _read_trace(project)["skill"] == ""

    def test_skill_tool_without_session_id_does_not_touch_trace(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        _write_trace(
            project,
            {"tid": "t1", "session_id": "s0", "expected_route": "claude-direct", "skill": ""},
        )
        data = {"cwd": str(project), "tool_name": "Skill", "tool_input": {"skill": "review"}}

        _run_main(audit_route, data, monkeypatch)

        assert _read_trace(project)["skill"] == ""


class TestSubagentStartCtxSkill:
    """`subagent_start` の ctx.skill に起動中のスキルが入ることのテスト。"""

    def test_records_skill_of_same_session(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        _write_trace(project, {"tid": "t1", "session_id": "s1", "skill": "review"})
        data = {
            "session_id": "s1",
            "agent_id": "a1",
            "agent_type": "code-reviewer",
            "cwd": str(project),
        }

        events = _run_main(audit_subagent_start, data, monkeypatch)

        event_type, payload, kwargs = events[0]
        assert event_type == "subagent_start"
        assert kwargs["ctx"] == {"skill": "review", "phase": None}
        assert kwargs["ptid"] == "t1"
        sub_trace = json.loads(
            (project / ".claude" / "state" / "audit-subagent-a1.json").read_text(encoding="utf-8")
        )
        assert sub_trace["agent_type"] == "code-reviewer"

    def test_skill_of_other_session_is_not_used(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        _write_trace(project, {"tid": "t1", "session_id": "s0", "skill": "review"})
        data = {"session_id": "s1", "agent_id": "a1", "agent_type": "tester", "cwd": str(project)}

        events = _run_main(audit_subagent_start, data, monkeypatch)

        assert events[0][2]["ctx"] == {"skill": None, "phase": None}


class TestSubagentEndAgentType:
    """`subagent_end` の agent_type 補完と、内部エージェントの除外のテスト。"""

    def test_internal_agent_without_start_is_not_recorded(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        data = {"session_id": "s1", "agent_id": "a9", "agent_type": "", "cwd": str(project)}

        events = _run_main(audit_subagent_end, data, monkeypatch)

        assert events == []

    def test_empty_agent_type_is_filled_from_start_trace(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        start = {"session_id": "s1", "agent_id": "a1", "agent_type": "researcher"}
        _run_main(audit_subagent_start, {**start, "cwd": str(project)}, monkeypatch)
        data = {"session_id": "s1", "agent_id": "a1", "agent_type": "", "cwd": str(project)}

        events = _run_main(audit_subagent_end, data, monkeypatch)

        assert events[0][0] == "subagent_end"
        assert events[0][1]["agent_type"] == "researcher"
        assert not (project / ".claude" / "state" / "audit-subagent-a1.json").exists()

    def test_end_with_agent_type_is_recorded_without_start_trace(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project = _make_project(tmp_path)
        data = {"session_id": "s1", "agent_id": "a2", "agent_type": "tester", "cwd": str(project)}

        events = _run_main(audit_subagent_end, data, monkeypatch)

        assert events[0][1]["agent_type"] == "tester"


# ---------------------------------------------------------------------------
# agy（EV-05 / ADR-20261201-074）
# ---------------------------------------------------------------------------


def _run_cli_main(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    stdout: str = "ok",
    exit_code: int | None = 0,
) -> dict:
    """`audit_cli.main()` を実行し、emit された cli_call を返す（無ければ空 dict）。"""
    (tmp_path / ".claude").mkdir(exist_ok=True)
    data = {
        "session_id": "s1",
        "cwd": str(tmp_path),
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "tool_response": {"stdout": stdout, "exit_code": exit_code, "duration_ms": 10},
    }
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
    captured: dict = {}

    def fake_emit_event(event_type: str, payload: dict, **kwargs: object) -> dict:
        captured["type"] = event_type
        captured["payload"] = payload
        captured["count"] = captured.get("count", 0) + 1
        return payload

    monkeypatch.setattr(audit_cli, "emit_event", fake_emit_event)
    audit_cli.main()
    return captured


class TestAgyCliCall:
    """EV-05: `agy -p` を cli_call として記録し、それ以外は記録しない。"""

    def test_agy_records_cli_call_with_model_and_masking(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        command = (
            'agy -p "Research. api_key=sk-abcdefghijklmnopqrstuvwx" '
            "--model gemini-4-neon-high --print-timeout 900s < /dev/null 2>/dev/null"
        )
        captured = _run_cli_main(tmp_path, monkeypatch, command)
        assert captured["type"] == "cli_call"
        payload = captured["payload"]
        assert payload["tool"] == "antigravity"
        assert payload["model"] == "gemini-4-neon-high"
        assert "sk-abcdefghijklmnopqrstuvwx" not in payload["prompt"]
        assert "[REDACTED]" in payload["prompt"]

    def test_agy_prompt_file_form_is_read_and_masked(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        prompt_file = tmp_path / "codex-prompt.abc123"
        prompt_file.write_text("Compare. token=sk-abcdefghijklmnopqrstuvwx\n")
        command = (
            f"agy -p \"$(cat '{prompt_file}')\" --model gemini-4-neon-high "
            "--output-format json < /dev/null 2>/dev/null"
        )
        captured = _run_cli_main(tmp_path, monkeypatch, command)
        assert captured["payload"]["tool"] == "antigravity"
        assert captured["payload"]["prompt"].startswith("Compare.")
        assert "sk-abcdefghijklmnopqrstuvwx" not in captured["payload"]["prompt"]
        assert "$(cat" not in captured["payload"]["prompt"]

    def test_agy_standard_procedure_prompt_txt_is_recorded(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        agy_dir = tmp_path / "agy.Xy12Ab"
        agy_dir.mkdir(mode=0o700)
        (agy_dir / "prompt.txt").write_text("Survey. token=sk-abcdefghijklmnopqrstuvwx\n")
        command = (
            f"agy -p \"$(cat '{agy_dir}/prompt.txt')\" --model gemini-4-neon-high "
            "--print-timeout 900s < /dev/null"
        )
        captured = _run_cli_main(tmp_path, monkeypatch, command)
        assert captured["type"] == "cli_call"
        assert captured["payload"]["prompt"].startswith("Survey.")
        assert "sk-abcdefghijklmnopqrstuvwx" not in captured["payload"]["prompt"]

    def test_agy_prompt_txt_outside_agy_dir_or_symlink_is_not_read(self, tmp_path: Path) -> None:
        other = tmp_path / "other.Xy12Ab"
        other.mkdir()
        (other / "prompt.txt").write_text("secret")
        agy_dir = tmp_path / "agy.Zz99Ab"
        agy_dir.mkdir(mode=0o700)
        (agy_dir / "prompt.txt").symlink_to(other / "prompt.txt")
        for path in (other / "prompt.txt", agy_dir / "prompt.txt"):
            command = f"agy -p \"$(cat '{path}')\" < /dev/null"
            assert audit_cli.extract_agy_prompt(command) is None

    def test_codex_does_not_read_agy_prompt_txt(self, tmp_path: Path) -> None:
        agy_dir = tmp_path / "agy.Xy12Ab"
        agy_dir.mkdir(mode=0o700)
        (agy_dir / "prompt.txt").write_text("x")
        command = f"codex exec \"$(cat '{agy_dir}/prompt.txt')\" < /dev/null"
        assert audit_cli.extract_codex_prompt(command) is None

    @pytest.mark.parametrize("flag", ["--print", "--prompt"])
    def test_long_prompt_flags_are_recorded(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: str
    ) -> None:
        captured = _run_cli_main(tmp_path, monkeypatch, f'agy {flag} "hello" < /dev/null')
        assert captured["payload"]["tool"] == "antigravity"
        assert captured["payload"]["prompt"] == "hello"

    @pytest.mark.parametrize(
        ("command", "tool", "model"),
        [
            ('true\n/usr/local/bin/agy --prompt="hello" --model=neon', "antigravity", "neon"),
            ("timeout 1.5h ./agy --prompt=hello --model=neon", "antigravity", "neon"),
            ("timeout 30m ./agy --print=hello --model=neon", "antigravity", "neon"),
            ('true\n./codex exec --model=codex-model "hello"', "codex", "codex-model"),
            ('timeout 90s /bin/codex exec -m codex-model "hello"', "codex", "codex-model"),
            ('timeout 2d ./codex exec -m codex-model --full-auto "hello"', "codex", "codex-model"),
        ],
    )
    def test_cli_forms_record_prompt_and_model(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        command: str,
        tool: str,
        model: str,
    ) -> None:
        captured = _run_cli_main(tmp_path, monkeypatch, command)
        assert captured["type"] == "cli_call"
        assert captured["payload"]["tool"] == tool
        assert captured["payload"]["prompt"] == "hello"
        assert captured["payload"]["model"] == model

    @pytest.mark.parametrize(
        ("command", "tool", "prompt"),
        [
            ('# don\'t forget\nagy -p "x"', "antigravity", "x"),
            ('# don\'t\ncodex exec "hi"', "codex", "hi"),
            ("# ignored; codex exec 'fake'\nagy -p \"x\"", "antigravity", "x"),
            ('codex exec "hi" # ignored', "codex", "hi"),
        ],
    )
    def test_cli_calls_with_comments_are_recorded(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str, tool: str, prompt: str
    ) -> None:
        captured = _run_cli_main(tmp_path, monkeypatch, command)
        assert captured["payload"]["tool"] == tool
        assert captured["payload"]["prompt"] == prompt

    def test_model_is_read_from_flags_and_not_from_prompt(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        command = 'agy --prompt="literal --model=fake" --model=neon'
        captured = _run_cli_main(tmp_path, monkeypatch, command)
        assert captured["payload"]["model"] == "neon"
        assert captured["payload"]["prompt"] == "literal --model=fake"

    @pytest.mark.parametrize(
        "command",
        [
            "agy models",
            "agy --version",
            'agy --prompt-interactive "interactive"',
            "agy --prompt-interactive=interactive",
            'echo "example;\n/usr/local/bin/agy --prompt=hello"',
            "cat <<'DOC'\n./agy --prompt=hello\nDOC",
            'printf "%s" "/usr/local/bin/agy" --prompt=hello',
            "timeout 30x /usr/local/bin/agy --print=hello",
            'gemini -p "legacy" 2>/dev/null',
            "gemini -m gemini-2.5-pro -p 'legacy'",
        ],
    )
    def test_non_target_commands_are_not_recorded(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
    ) -> None:
        assert _run_cli_main(tmp_path, monkeypatch, command) == {}

    def test_codex_with_agy_in_prompt_is_codex(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        command = 'codex exec --full-auto "compare with agy -p approach" < /dev/null 2>/dev/null'
        captured = _run_cli_main(tmp_path, monkeypatch, command)
        assert captured["payload"]["tool"] == "codex"

    @pytest.mark.parametrize("codex_first", [False, True])
    def test_bash_records_one_event_and_prioritizes_codex(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex_first: bool
    ) -> None:
        agy = "./agy --prompt=agy"
        codex = './codex exec -m codex-model --full-auto "codex"'
        commands = (codex, agy) if codex_first else (agy, codex)
        captured = _run_cli_main(tmp_path, monkeypatch, "\n".join(commands))
        assert captured["count"] == 1
        assert captured["payload"]["tool"] == "codex"
        assert captured["payload"]["prompt"] == "codex"

    def test_extract_agy_prompt_variants(self) -> None:
        assert audit_cli.extract_agy_prompt("agy -p 'Compare libs' 2>/dev/null") == "Compare libs"
        assert audit_cli.extract_agy_prompt("agy models") is None

    def test_route_detects_agy_not_gemini(self) -> None:
        data = {"tool_name": "Bash", "tool_input": {"command": 'agy -p "compare with codex"'}}
        assert audit_route.detect_route(data)[0] == "bash:agy"
        data = {"tool_name": "Bash", "tool_input": {"command": 'gemini -p "x"'}}
        assert audit_route.detect_route(data)[0] is None


@pytest.fixture
def agy_run_dir(tmp_path: Path) -> Path:
    run_dir = tmp_path / "agy.Xy12Ab"
    run_dir.mkdir(mode=0o700)
    (run_dir / "prompt.txt").write_text("Survey.\n", encoding="utf-8")
    return run_dir


def _agy_redirected_command(run_dir: Path) -> str:
    return (
        f"agy -p \"$(cat '{run_dir}/prompt.txt')\" --model neon --print-timeout 30m \\\n"
        f"  < /dev/null > '{run_dir}/out.md' 2> '{run_dir}/err.log'; echo $? > '{run_dir}/exit'"
    )


class TestAgyRedirectedCliCall:
    @pytest.mark.parametrize(
        ("recorded_exit", "stdout_file", "success", "response"),
        [
            (0, "Survey results.\n", True, "Survey results.\n"),
            (1, "Partial results.\n", False, "Partial results.\n"),
            (0, "", False, ""),
            (0, None, False, ""),
            (1, None, False, ""),
        ],
    )
    def test_standard_procedure_records_files_outside_hook_tmpdir(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        agy_run_dir: Path,
        recorded_exit: int,
        stdout_file: str | None,
        success: bool,
        response: str,
    ) -> None:
        hook_tmpdir = tmp_path / "hook-tmp"
        hook_tmpdir.mkdir()
        monkeypatch.setenv("TMPDIR", str(hook_tmpdir))
        (agy_run_dir / "exit").write_text(f"{recorded_exit}\n", encoding="utf-8")
        if stdout_file is not None:
            (agy_run_dir / "out.md").write_text(stdout_file, encoding="utf-8")
        payload = _run_cli_main(
            tmp_path, monkeypatch, _agy_redirected_command(agy_run_dir), stdout=""
        )["payload"]
        assert payload["prompt"] == "Survey.\n"
        assert payload["success"] is success
        assert payload["exit_code"] == recorded_exit
        assert payload["response"] == response
        assert payload["error_type"] == ("unknown" if recorded_exit else None)

    @pytest.mark.parametrize(
        ("exit_file", "bash_stdout", "bash_exit", "success"),
        [
            (None, "moved to the background", 0, True),
            (None, "", 0, False),
            ("", "bash output", 1, False),
            ("invalid\n", "bash output", None, False),
        ],
    )
    def test_missing_or_unreadable_exit_uses_bash_result(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        agy_run_dir: Path,
        exit_file: str | None,
        bash_stdout: str,
        bash_exit: int | None,
        success: bool,
    ) -> None:
        if exit_file is not None:
            (agy_run_dir / "exit").write_text(exit_file, encoding="utf-8")
        (agy_run_dir / "out.md").write_text("Unconfirmed output", encoding="utf-8")
        payload = _run_cli_main(
            tmp_path, monkeypatch, _agy_redirected_command(agy_run_dir), bash_stdout, bash_exit
        )["payload"]
        assert payload["success"] is success
        assert payload["exit_code"] == bash_exit
        assert payload["response"] == bash_stdout

    @pytest.mark.parametrize("linked_file", ["exit", "out.md"])
    def test_symlinked_result_file_is_refused(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        agy_run_dir: Path,
        linked_file: str,
    ) -> None:
        for name, content in [("exit", "0\n"), ("out.md", "file response")]:
            path = agy_run_dir / name
            if name == linked_file:
                target = tmp_path / name
                target.write_text(content, encoding="utf-8")
                path.symlink_to(target)
            else:
                path.write_text(content, encoding="utf-8")
        payload = _run_cli_main(
            tmp_path, monkeypatch, _agy_redirected_command(agy_run_dir), "bash output", 1
        )["payload"]
        assert payload["success"] is False
        assert payload["exit_code"] == (1 if linked_file == "exit" else 0)
        assert payload["response"] == ("bash output" if linked_file == "exit" else "")

    @pytest.mark.parametrize(
        "different_part", ["stdout", "exit", "no stdout", "stderr only", "no echo"]
    )
    def test_other_redirections_use_bash_result(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        agy_run_dir: Path,
        different_part: str,
    ) -> None:
        other_dir = tmp_path / "agy.Ab34Cd"
        other_dir.mkdir(mode=0o700)
        for directory in (agy_run_dir, other_dir):
            (directory / "exit").write_text("1\n", encoding="utf-8")
            (directory / "out.md").write_text("file response", encoding="utf-8")
        command = _agy_redirected_command(agy_run_dir)
        if different_part == "stdout":
            command = command.replace(f"{agy_run_dir}/out.md", f"{other_dir}/out.md")
        elif different_part == "exit":
            command = command.replace(f"{agy_run_dir}/exit", f"{other_dir}/exit")
        elif different_part == "no stdout":
            command = command.replace(f" > '{agy_run_dir}/out.md'", "")
        elif different_part == "stderr only":
            command = command.replace(f" > '{agy_run_dir}/out.md'", f" 2> '{agy_run_dir}/out.md'")
        else:
            command = command.replace("echo $?", "echo 1")
        payload = _run_cli_main(tmp_path, monkeypatch, command)["payload"]
        assert payload["success"] is True
        assert payload["exit_code"] == 0
        assert payload["response"] == "ok"

    def test_oversized_stdout_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, agy_run_dir: Path
    ) -> None:
        (agy_run_dir / "exit").write_text("0\n", encoding="utf-8")
        (agy_run_dir / "out.md").write_bytes(b"A" * (audit_cli.CODEX_PROMPT_FILE_MAX_BYTES + 1))
        payload = _run_cli_main(tmp_path, monkeypatch, _agy_redirected_command(agy_run_dir))[
            "payload"
        ]
        assert payload["success"] is False
        assert payload["response"] == ""

    def test_stdout_secrets_are_masked_before_truncation(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, agy_run_dir: Path
    ) -> None:
        secret = "ghp_" + "a" * 36
        prefix = "A" * (audit_cli.MAX_PROMPT_CHARS - 31) + " "
        (agy_run_dir / "exit").write_text("0\n", encoding="utf-8")
        (agy_run_dir / "out.md").write_text(f"{prefix}{secret} " + "B" * 100, encoding="utf-8")
        payload = _run_cli_main(tmp_path, monkeypatch, _agy_redirected_command(agy_run_dir))[
            "payload"
        ]
        response = payload["response"]
        assert payload["success"] is True
        assert response.startswith(f"{prefix}[REDACTED]")
        assert "ghp_" not in response
        assert len(response) == audit_cli.MAX_PROMPT_CHARS + len("...[truncated]")
        assert response.endswith("...[truncated]")

    def test_files_under_symlinked_ancestor_are_read(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, agy_run_dir: Path
    ) -> None:
        (agy_run_dir / "exit").write_text("0\n", encoding="utf-8")
        (agy_run_dir / "out.md").write_text("file response", encoding="utf-8")
        alias = tmp_path / "alias"
        alias.symlink_to(agy_run_dir.parent, target_is_directory=True)
        command = _agy_redirected_command(alias / agy_run_dir.name)

        payload = _run_cli_main(tmp_path, monkeypatch, command, "", 1)["payload"]
        assert payload["prompt"] == "Survey.\n"
        assert payload["success"] is True
        assert payload["exit_code"] == 0
        assert payload["response"] == "file response"

    def test_symlinked_run_directory_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, agy_run_dir: Path
    ) -> None:
        alias = tmp_path / "agy.Ab34Cd"
        alias.symlink_to(agy_run_dir, target_is_directory=True)
        assert _run_cli_main(tmp_path, monkeypatch, _agy_redirected_command(alias)) == {}

    def test_run_directory_with_mode_0755_is_refused(self, agy_run_dir: Path) -> None:
        agy_run_dir.chmod(0o755)
        assert audit_cli._read_agy_file(agy_run_dir / "prompt.txt") is None

    def test_run_path_with_parent_traversal_is_refused(self, agy_run_dir: Path) -> None:
        path = agy_run_dir / ".." / agy_run_dir.name / "prompt.txt"
        assert audit_cli._read_agy_file(path) is None

    @pytest.mark.parametrize("foreign_owner_path", [".", "prompt.txt"])
    def test_path_owned_by_another_user_is_refused(
        self, agy_run_dir: Path, monkeypatch: pytest.MonkeyPatch, foreign_owner_path: str
    ) -> None:
        foreign_inode = (agy_run_dir / foreign_owner_path).stat().st_ino
        original_fstat = os.fstat

        def fstat_with_foreign_owner(fd: int) -> os.stat_result:
            info = original_fstat(fd)
            if info.st_ino != foreign_inode:
                return info
            fields = list(info)
            fields[stat.ST_UID] = os.geteuid() + 1
            return os.stat_result(fields)

        monkeypatch.setattr(audit_cli.os, "fstat", fstat_with_foreign_owner)
        assert audit_cli._read_agy_file(agy_run_dir / "prompt.txt") is None
