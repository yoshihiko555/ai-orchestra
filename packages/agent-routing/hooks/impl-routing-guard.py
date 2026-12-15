#!/usr/bin/env python3
"""人の入力ごとに、メインセッションのコード編集の上限を判定する。"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import secrets
import shlex
import stat
import sys
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, redirect_stderr, suppress
from difflib import SequenceMatcher
from io import StringIO
from itertools import chain
from pathlib import Path
from typing import Any

from route_config import (
    DEFAULT_IMPL_MAX_DIRECT_LINES,
    DISABLED_VALUES,
    classify_impl_path,
    emit_route_audit_event,
    impl_routing_enabled,
    installed_agents,
    is_harness_prompt,
    load_impl_settings,
    resolve_impl_agent_with_source,
    validated_impl_code_extensions,
    warn_invalid_impl_setting,
)
from route_config import (
    resolve_impl_agent as resolve_impl_agent,
)

# isort: split
# route_config が hook_common の検索パスを設定する。
from hook_common import load_cli_tools_config, read_regular_file_bytes
from hook_common import open_directory_nofollow as _open_directory
from suggestion_common import is_subagent_context

EDIT_TOOLS = frozenset({"Edit", "MultiEdit", "Write", "NotebookEdit"})
# cd の前に来ても cd の効果を変えない語（グループの開始と制御構文の予約語）。
BASH_LEADING_KEYWORDS = frozenset({"{", "!", "if", "then", "else", "elif", "while", "until", "do"})
ROUTING_SOURCE_REASONS = {
    "paths": "担当は implementation_routing の paths で決まりました。",
    "test_patterns": "担当は implementation_routing のテストのパターンで決まりました。",
    "extensions": "担当は implementation_routing の拡張子の表で決まりました。",
    "default": "担当は implementation_routing の既定の担当で決まりました。",
    "not_installed": "表の担当が導入されていないため、既定の担当にしました。",
}
STATE_DIRECTORY = (".claude", "state", "impl-routing")
STATE_NAME_PATTERN = re.compile(r"[0-9a-f]{64}\.json")
STATE_LOCK_SUFFIX = ".lock"
STATE_MAX_AGE_SEC = 7 * 24 * 60 * 60
LOCK_TIMEOUT_SEC = 2.0
LOCK_RETRY_INTERVAL_SEC = 0.02
MAX_DIFF_LINES = 300
MAX_DIFF_CHARS = 2_000_000
MAX_SOURCE_BYTES = 1_000_000
MAX_STATE_BYTES = 4096


def _load_impl_settings(project_dir: Path) -> Mapping[str, object]:
    return load_impl_settings(project_dir, loader=load_cli_tools_config)


def _line_count(source: str) -> int:
    return source.count("\n") + (1 if source and not source.endswith("\n") else 0)


def changed_lines(old: str, new: str) -> int:
    if len(old) + len(new) > MAX_DIFF_CHARS:
        return max(_line_count(old), _line_count(new))

    old_lines = old.splitlines()
    new_lines = new.splitlines()
    old_end, new_end = len(old_lines), len(new_lines)
    start = 0
    while start < min(old_end, new_end) and old_lines[start] == new_lines[start]:
        start += 1
    while start < min(old_end, new_end) and old_lines[old_end - 1] == new_lines[new_end - 1]:
        old_end -= 1
        new_end -= 1

    max_middle_lines = max(old_end, new_end) - start
    if max_middle_lines > MAX_DIFF_LINES:
        # 同じ行が多いと SequenceMatcher が二乗時間かかるため、差分の上限だけを返す。
        return max_middle_lines
    diff = SequenceMatcher(None, old_lines[start:old_end], new_lines[start:new_end], autojunk=False)
    added = removed = 0
    for tag, old_start, old_end, new_start, new_end in diff.get_opcodes():
        if tag in ("insert", "replace"):
            added += new_end - new_start
        if tag in ("delete", "replace"):
            removed += old_end - old_start
    return max(added, removed)


def _read_regular_file(directory_fd: int, name: str, max_bytes: int) -> str:
    return read_regular_file_bytes(directory_fd, name, max_bytes).decode("utf-8")


def _read_previous_source(project_dir: Path, path: Path) -> str | None:
    try:
        with _open_directory(project_dir, path.parts[:-1]) as directory_fd:
            return _read_regular_file(directory_fd, path.name, MAX_SOURCE_BYTES)
    except (OSError, ValueError):
        return None


def _count_edit_lines(
    tool: str, tool_input: dict[str, Any], project_dir: Path, path: Path, limit: int
) -> int:
    if tool == "NotebookEdit":
        if tool_input.get("edit_mode") == "delete":
            return 0
        return len(tool_input.get("new_source", "").splitlines())
    if tool == "Write":
        previous = _read_previous_source(project_dir, path)
        return changed_lines(previous or "", tool_input.get("content", ""))

    edits = tool_input.get("edits", []) if tool == "MultiEdit" else [tool_input]
    last_replace_all = max(
        (
            index
            for index, edit in enumerate(edits)
            if edit.get("replace_all") is True and edit.get("old_string")
        ),
        default=-1,
    )
    source = _read_previous_source(project_dir, path) if last_replace_all >= 0 else None
    lines = 0
    for index, edit in enumerate(edits):
        old = edit.get("old_string", "")
        new = edit.get("new_string", "")
        replace_all = edit.get("replace_all") is True
        if source is None or not old or not replace_all:
            lines += changed_lines(old, new)
        elif "\n" in old or "\n" in new or "\r" in old or "\r" in new:
            lines += changed_lines(old, new) * source.count(old)
        else:
            lines += sum(old in line for line in source.splitlines())
        if lines > limit:
            break
        if source is not None and index < last_replace_all:
            source = source.replace(old, new, -1 if replace_all else 1)
    return lines


def _open_session_lock(directory_fd: int, name: str, *, create: bool) -> int | None:
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    if not create:
        return os.open(name, flags, dir_fd=directory_fd)
    # macOS では O_CREAT だけだと同時に初めて開く一方が ENOENT になることがある。
    try:
        return os.open(name, flags | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory_fd)
    except FileExistsError:
        with suppress(FileNotFoundError):
            return os.open(name, flags, dir_fd=directory_fd)
    return None


def _flock_until(lock_fd: int, deadline: float) -> None:
    while True:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("lock timeout") from None
            time.sleep(min(LOCK_RETRY_INTERVAL_SEC, remaining))


def _is_named_session_lock(directory_fd: int, name: str, lock_fd: int) -> bool:
    with suppress(FileNotFoundError):
        entry = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        return stat.S_ISREG(entry.st_mode) and os.path.samestat(entry, os.fstat(lock_fd))
    return False


@contextmanager
def _lock_session(
    directory_fd: int, state_name: str, *, timeout: float | None = None, create: bool = True
) -> Iterator[int]:
    # 状態ファイルは置換で inode が変わるため、同じセッションの操作は別のファイルで直列化する。
    name = state_name + STATE_LOCK_SUFFIX
    deadline = time.monotonic() + (LOCK_TIMEOUT_SEC if timeout is None else timeout)
    while True:
        lock_fd = _open_session_lock(directory_fd, name, create=create)
        if lock_fd is not None:
            try:
                if not stat.S_ISREG(os.fstat(lock_fd).st_mode):
                    raise ValueError("invalid lock file type")
                _flock_until(lock_fd, deadline)
                if _is_named_session_lock(directory_fd, name, lock_fd):
                    yield lock_fd
                    return
            finally:
                os.close(lock_fd)
        if time.monotonic() >= deadline:
            raise TimeoutError("lock timeout")


def _read_cumulative(directory_fd: int, state_name: str) -> int:
    try:
        state = json.loads(_read_regular_file(directory_fd, state_name, MAX_STATE_BYTES))
    except FileNotFoundError:
        return 0
    cumulative = state.get("cumulative") if isinstance(state, dict) else None
    if type(cumulative) is not int or cumulative < 0:
        raise ValueError("invalid cumulative line count")
    return cumulative


def _write_cumulative(directory_fd: int, state_name: str, cumulative: int) -> None:
    temporary_name = f".{secrets.token_hex(16)}.tmp"
    file_fd = os.open(
        temporary_name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
        0o600,
        dir_fd=directory_fd,
    )
    try:
        with os.fdopen(file_fd, "w", encoding="utf-8") as stream:
            json.dump({"cumulative": cumulative}, stream)
        os.replace(temporary_name, state_name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
    except BaseException:
        with suppress(OSError):
            os.unlink(temporary_name, dir_fd=directory_fd)
        raise


def _reset_cumulative(project_dir: Path, state_name: str) -> None:
    with (
        suppress(OSError, ValueError),
        _open_directory(project_dir, STATE_DIRECTORY, create=True) as directory_fd,
        _lock_session(directory_fd, state_name),
    ):
        _write_cumulative(directory_fd, state_name, 0)


def _stale_state_entry(directory_fd: int, name: str, cutoff: float) -> os.stat_result | None:
    entry = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    if stat.S_ISREG(entry.st_mode) and entry.st_mtime < cutoff:
        return entry
    return None


def _state_entry_is_absent(directory_fd: int, name: str) -> bool:
    try:
        os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return True
    return False


def _remove_stale_state(project_dir: Path, current_state_name: str) -> None:
    current_lock_name = current_state_name + STATE_LOCK_SUFFIX
    with (
        suppress(OSError, ValueError),
        _open_directory(project_dir, STATE_DIRECTORY) as directory_fd,
    ):
        cutoff = time.time() - STATE_MAX_AGE_SEC
        names = set(os.listdir(directory_fd))
        for name in names:
            if name in (current_state_name, current_lock_name):
                continue
            state_name = name.removesuffix(STATE_LOCK_SUFFIX)
            if not STATE_NAME_PATTERN.fullmatch(state_name):
                continue
            with suppress(OSError, ValueError):
                candidate = _stale_state_entry(directory_fd, name, cutoff)
                if candidate is None:
                    continue
                if name == state_name:
                    lock_name = name + STATE_LOCK_SUFFIX
                    with _lock_session(directory_fd, state_name, timeout=0) as lock_fd:
                        if _stale_state_entry(directory_fd, name, cutoff) is None:
                            continue
                        os.unlink(name, dir_fd=directory_fd)
                        # 大文字小文字を区別しないファイルシステムでも名前の完全一致を求める。
                        if (lock_name in names or lock_name in os.listdir(directory_fd)) and (
                            _is_named_session_lock(directory_fd, lock_name, lock_fd)
                        ):
                            os.unlink(lock_name, dir_fd=directory_fd)
                elif _state_entry_is_absent(directory_fd, state_name):
                    with _lock_session(
                        directory_fd, state_name, timeout=0, create=False
                    ) as lock_fd:
                        if not _state_entry_is_absent(directory_fd, state_name):
                            continue
                        orphan = _stale_state_entry(directory_fd, name, cutoff)
                        if (
                            orphan is not None
                            and os.path.samestat(candidate, orphan)
                            and os.path.samestat(orphan, os.fstat(lock_fd))
                        ):
                            os.unlink(name, dir_fd=directory_fd)


def _accumulate_if_allowed(project_dir: Path, state_name: str, lines: int, limit: int) -> int:
    if state_name:
        try:
            with (
                _open_directory(project_dir, STATE_DIRECTORY, create=True) as directory_fd,
                _lock_session(directory_fd, state_name),
            ):
                cumulative = _read_cumulative(directory_fd, state_name)
                if cumulative + lines <= limit:
                    _write_cumulative(directory_fd, state_name, cumulative + lines)
                return cumulative
        except (OSError, ValueError, RecursionError):
            # 既存の合計だけ読めても保存できなければ、その編集の行数で判定する。
            print(
                "impl-routing-guard: 合計の状態を保存できないため、この編集の行数だけで判定しました",
                file=sys.stderr,
            )
    return 0


def _relative_project_path(project_dir: Path, filename: object) -> Path | None:
    if not isinstance(filename, str) or not filename:
        return None
    return classify_impl_path(project_dir, filename)[0]


def _bash_segment_targets(tokens: list[str]) -> Iterator[str]:
    for token, target in zip(tokens, tokens[1:]):
        if token in (">", ">>"):
            yield target

    # リダイレクト先を sed や tee の引数としても拾うのを避ける。
    end = next((index for index, token in enumerate(tokens) if token.startswith(("<", ">"))), None)
    args = tokens[:end]
    if len(args) >= 2 and args[0] == "tee":
        yield from args[2:] if args[1] == "-a" else args[1:]
    if len(args) >= 4 and args[0] == "sed" and args[1].startswith("-i"):
        if args[-2] not in ("-e", "-f"):
            yield args[-1]


def _bash_unquote(word: str) -> str:
    return word[1:-1] if word.startswith(("'", '"')) else word


def _bash_line_tokens(line: str) -> list[str]:
    lexer = shlex.shlex(line, posix=False, punctuation_chars=True)
    lexer.whitespace_split = True
    return list(lexer)


def _bash_mask_substitutions(line: str) -> str:
    if "$(" not in line:
        return line
    # shlex が未引用の $(...) を分割し、中身や接尾辞を独立したパスと誤認するのを防ぐ。
    parts: list[str] = []
    offset = depth = 0
    for match in re.finditer(r"""\\.|'[^']*'|"(?:\\.|[^"\\])*"|\$\(|[()]""", line):
        token = match[0]
        if token == "$(" and depth == 0:
            parts.append(line[offset : match.start()] + "$")
            offset = len(line)
            depth = 1
        elif depth and token in ("$(", "("):
            depth += 1
        elif depth and token == ")":
            depth -= 1
            if depth == 0:
                offset = match.end()
    parts.append(line[offset:])
    return "".join(parts)


def _bash_cd_base(tokens: list[str], base_dir: Path | None) -> Path | None:
    words = iter(tokens)
    command_word = next((word for word in words if word not in BASH_LEADING_KEYWORDS), "")
    if _bash_unquote(command_word) != "cd":
        return base_dir

    destination = "~"
    skip_options = True
    for token in words:
        if token.startswith(("<", ">")):
            break
        word = _bash_unquote(token)
        if skip_options and word == "--":
            skip_options = False
        elif not skip_options or word not in ("-L", "-P", "-e", "-@"):
            destination = word
            break

    if destination.startswith(("$", "-")):
        return None
    path = Path(os.path.expanduser(destination))
    if path.is_absolute():
        return path
    return base_dir / path if base_dir is not None else None


def _bash_write_targets(command: str, project_dir: Path) -> Iterator[str]:
    # サブシェル内の cd もコマンド末尾まで有効とみなすため、後続の書き込みを見逃すことがある。
    base_dir: Path | None = project_dir
    for line in command.splitlines():
        try:
            raw_tokens = _bash_line_tokens(line)
            masked = _bash_mask_substitutions(line)
            tokens = raw_tokens if masked == line else _bash_line_tokens(masked)
        except ValueError:
            continue
        segment: list[str] = []
        for token in [*tokens, ";"]:
            if token.strip("()") not in ("", ";", "&&", "||", "|", "&"):
                segment.append(token)
                continue
            for word in _bash_segment_targets(segment):
                target = _bash_unquote(word)
                if not target or target.startswith("$"):
                    continue
                path = Path(os.path.expanduser(target))
                if path.is_absolute():
                    yield str(path)
                elif base_dir is not None:
                    yield str(base_dir / path)
            base_dir = _bash_cd_base(segment, base_dir)
            segment = []
        # ヒアドキュメントの本文をコマンドの引数と誤認して記録しない。
        if any(token.startswith("<<") and token != "<<<" for token in raw_tokens):
            break


def _emit_routing_event(project_dir: Path, session_id: str, record: Mapping[str, object]) -> None:
    emit_route_audit_event(
        "impl_routing",
        record,
        session_id=session_id,
        project_dir=str(project_dir),
        error_prefix="impl-routing-guard",
    )


def _deny(path: str, agent: str, source: str, limit: int, total: int, remaining: int) -> None:
    reason = (
        f"[Implementation Routing] {path} の編集で変更行数の合計が {total} 行になり、"
        f"上限の {limit} 行を超えます。直接編集できる残り行数は {remaining} 行です。"
        f'担当の {agent} に Agent(subagent_type="{agent}", prompt="...") で委譲してください。'
        "Bash でファイルを書き込んでこの判定を迂回しないでください。"
        f"{ROUTING_SOURCE_REASONS[source]}"
        "委譲の prompt には、対象ファイル・変更の内容・受け入れ条件を書いてください。"
    )
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                }
            }
        )
    )


def _judge_tool(
    payload: dict[str, Any], project_dir: Path, session_id: str, state_name: str
) -> None:
    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict) or not isinstance(tool, str):
        return

    if tool == "Bash":
        command = tool_input.get("command", "")
        if not isinstance(command, str):
            return
        filenames = _bash_write_targets(command, project_dir)
    elif tool in EDIT_TOOLS:
        path_key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        filenames = iter((tool_input.get(path_key),))
    else:
        return

    relative_paths = (
        candidate
        for filename in filenames
        if (candidate := _relative_project_path(project_dir, filename)) is not None
    )
    first_path = next(relative_paths, None)
    if first_path is None:
        return

    settings = _load_impl_settings(project_dir)
    if not impl_routing_enabled(settings):
        return
    limit = settings.get("max_direct_lines", DEFAULT_IMPL_MAX_DIRECT_LINES)
    if type(limit) is not int or limit < 0:
        warn_invalid_impl_setting("max_direct_lines")
        limit = DEFAULT_IMPL_MAX_DIRECT_LINES
    extensions = validated_impl_code_extensions(settings)
    relative = next(
        (
            path
            for path in chain((first_path,), relative_paths)
            if path.suffix.lower() in extensions
        ),
        None,
    )
    if relative is None:
        return

    path = relative.as_posix()
    agent, source = resolve_impl_agent_with_source(path, settings, installed_agents(project_dir))
    if tool == "Bash":
        lines = cumulative = 0
        if state_name:
            with (
                suppress(OSError, ValueError, RecursionError),
                _open_directory(project_dir, STATE_DIRECTORY) as directory_fd,
            ):
                cumulative = _read_cumulative(directory_fd, state_name)
        decision = "bash_write"
    else:
        lines = _count_edit_lines(tool, tool_input, project_dir, relative, limit)
        cumulative = _accumulate_if_allowed(project_dir, state_name, lines, limit)
        decision = "deny" if cumulative + lines > limit else "allow"
    _emit_routing_event(
        project_dir,
        session_id,
        {
            "decision": decision,
            "tool": tool,
            "agent": agent,
            "source": source,
            "lines": lines,
            "cumulative": cumulative,
            "limit": limit,
            "ext": relative.suffix.lower(),
            "path": path,
        },
    )
    if decision == "deny":
        _deny(path, agent, source, limit, cumulative + lines, max(limit - cumulative, 0))


def _dispatch_hook_event() -> None:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeError):
        return
    if not isinstance(payload, dict) or is_subagent_context(payload):
        return
    if os.environ.get("ORCHEX_IMPL_ROUTING", "").strip().lower() in DISABLED_VALUES:
        return
    root = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd")
    if not isinstance(root, str) or not root:
        return
    try:
        project_dir = Path(root).resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return
    if not project_dir.is_dir():
        return

    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or not session_id.strip():
        session_id = ""
    state_name = f"{hashlib.sha256(session_id.encode()).hexdigest()}.json" if session_id else ""
    event = payload.get("hook_event_name")
    if event == "UserPromptSubmit":
        if not impl_routing_enabled(_load_impl_settings(project_dir)):
            return
        prompt = payload.get("prompt")
        if isinstance(prompt, str) and not is_harness_prompt(prompt):
            if state_name:
                _reset_cumulative(project_dir, state_name)
            _remove_stale_state(project_dir, state_name)
    elif event == "PreToolUse":
        _judge_tool(payload, project_dir, session_id, state_name)


def main() -> None:
    # 予期しない例外では例外名だけを出すため、判定中の警告は成功時にまとめて出す。
    diagnostics = StringIO()
    try:
        with redirect_stderr(diagnostics):
            _dispatch_hook_event()
    except Exception as exc:
        print(f"impl-routing-guard: {type(exc).__name__}", file=sys.stderr)
    else:
        sys.stderr.write(diagnostics.getvalue())


if __name__ == "__main__":
    main()
