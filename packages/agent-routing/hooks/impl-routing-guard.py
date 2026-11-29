#!/usr/bin/env python3
"""人の入力ごとに、メインセッションのコード編集の上限を判定する。"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import secrets
import shlex
import stat
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, redirect_stderr, suppress
from difflib import SequenceMatcher
from io import StringIO
from itertools import chain
from pathlib import Path
from typing import Any

from route_config import (
    DEFAULT_IMPL_MAX_DIRECT_LINES,
    has_project_config,
    is_harness_prompt,
    load_cli_tools_config,
    load_package_config,
    resolve_impl_agent_with_source,
    validated_impl_code_extensions,
    warn_invalid_impl_setting,
)
from route_config import (
    resolve_impl_agent as resolve_impl_agent,
)
from suggestion_common import is_subagent_context

EDIT_TOOLS = frozenset({"Edit", "MultiEdit", "Write", "NotebookEdit"})
DISABLED_VALUES = frozenset({"false", "off", "no", "0", "disabled"})
ROUTING_SOURCE_REASONS = {
    "paths": "担当は implementation_routing の paths で決まりました。",
    "test_patterns": "担当は implementation_routing のテストのパターンで決まりました。",
    "extensions": "担当は implementation_routing の拡張子の表で決まりました。",
    "default": "担当は implementation_routing の既定の担当で決まりました。",
    "not_installed": "表の担当が導入されていないため、既定の担当にしました。",
}
STATE_DIRECTORY = (".claude", "state", "impl-routing")
MAX_DIFF_LINES = 300
MAX_DIFF_CHARS = 2_000_000
MAX_SOURCE_BYTES = 1_000_000
MAX_STATE_BYTES = 4096
DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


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


@contextmanager
def _open_directory(root: Path, parts: tuple[str, ...], *, create: bool = False) -> Iterator[int]:
    directory_fd = os.open(root, DIRECTORY_FLAGS)
    try:
        for part in parts:
            if create:
                with suppress(FileExistsError):
                    os.mkdir(part, mode=0o700, dir_fd=directory_fd)
            child_fd = os.open(part, DIRECTORY_FLAGS, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = child_fd
        yield directory_fd
    finally:
        os.close(directory_fd)


def _read_regular_file(directory_fd: int, name: str, max_bytes: int) -> str:
    # FIFO などは通常ファイルか確認できる前に open で待ち得る。
    file_fd = os.open(name, READ_FLAGS, dir_fd=directory_fd)
    with os.fdopen(file_fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > max_bytes:
            raise ValueError("invalid file type or size")
        raw = stream.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("file exceeds size limit")
    return raw.decode("utf-8")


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


@contextmanager
def _lock_session(directory_fd: int, state_name: str) -> Iterator[None]:
    # 状態ファイルは置換で inode が変わるため、同じセッションの操作は別のファイルで直列化する。
    name = f"{state_name}.lock"
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    # macOS では O_CREAT だけだと同時に初めて開く一方が ENOENT になることがある。
    try:
        lock_fd = os.open(name, flags | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory_fd)
    except FileExistsError:
        lock_fd = os.open(name, flags, dir_fd=directory_fd)
    try:
        if not stat.S_ISREG(os.fstat(lock_fd).st_mode):
            raise ValueError("invalid lock file type")
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(lock_fd)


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
    try:
        relative = (project_dir / filename).resolve().relative_to(project_dir)
    except (OSError, RuntimeError, ValueError):
        return None
    if not relative.parts or relative.parts[0] == ".claude":
        return None
    return relative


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


def _bash_write_targets(command: str) -> Iterator[str]:
    for line in command.splitlines():
        lexer = shlex.shlex(line, posix=False, punctuation_chars=True)
        lexer.whitespace_split = True
        try:
            tokens = list(lexer)
        except ValueError:
            continue
        segment: list[str] = []
        for token in [*tokens, ";"]:
            if token in (";", "&&", "||", "|", "&"):
                for target in _bash_segment_targets(segment):
                    if target.startswith(("'", '"')):
                        target = target[1:-1]
                    yield target
                segment = []
            else:
                segment.append(token)
        # ヒアドキュメントの本文をコマンドの引数と誤認して記録しない。
        if any(token.startswith("<<") and token != "<<<" for token in tokens):
            break


def _installed_agents(project_dir: Path) -> set[str] | None:
    agents_dir = project_dir / ".claude" / "agents"
    if not agents_dir.exists():
        return None
    return {path.stem for path in agents_dir.glob("*.md") if path.is_file()}


def _emit_routing_event(project_dir: Path, session_id: str, record: dict[str, str | int]) -> None:
    try:
        if not session_id or not has_project_config("audit", "audit-flags.json", str(project_dir)):
            return
        flags = load_package_config("audit", "audit-flags.json", str(project_dir))
        features = flags.get("features") or {}
        route_audit = (features.get("route_audit") or {}) if isinstance(features, dict) else None
        if not isinstance(route_audit, dict) or not route_audit.get("enabled", True):
            return
        audit_hooks = str(Path(__file__).resolve().parents[2] / "audit" / "hooks")
        if audit_hooks not in sys.path:
            sys.path.insert(0, audit_hooks)
        from event_logger import emit_event

        emit_event("impl_routing", record, session_id=session_id, project_dir=str(project_dir))
    except Exception as exc:
        print(f"impl-routing-guard: {type(exc).__name__}", file=sys.stderr)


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


def _load_impl_settings(project_dir: Path) -> Mapping[str, object]:
    settings = load_cli_tools_config(str(project_dir)).get("implementation_routing")
    if isinstance(settings, Mapping):
        return settings
    if settings is False or (
        isinstance(settings, str) and settings.strip().lower() in DISABLED_VALUES
    ):
        return {"enabled": False}
    if settings is not None:
        warn_invalid_impl_setting()
    return {}


def _impl_routing_enabled(settings: Mapping[str, object]) -> bool:
    enabled = settings.get("enabled", True)
    if isinstance(enabled, bool):
        return enabled
    if type(enabled) is int and enabled == 0:
        return False
    if isinstance(enabled, str) and enabled.strip().lower() in DISABLED_VALUES:
        return False
    warn_invalid_impl_setting("enabled")
    return True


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
        filenames = _bash_write_targets(command)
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
    if not _impl_routing_enabled(settings):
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
    agent, source = resolve_impl_agent_with_source(path, settings, _installed_agents(project_dir))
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
        if not _impl_routing_enabled(_load_impl_settings(project_dir)):
            return
        prompt = payload.get("prompt")
        if state_name and isinstance(prompt, str) and not is_harness_prompt(prompt):
            _reset_cumulative(project_dir, state_name)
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
