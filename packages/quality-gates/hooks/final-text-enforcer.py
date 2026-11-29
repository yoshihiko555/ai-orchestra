#!/usr/bin/env python3
"""Stop hook: 最後の assistant メッセージにテキストがなければ出力を促す。

transcript は末尾だけを読み、本文をログ・audit・状態ファイルに残さない。
再入・サブエージェント・形式不正・読取失敗では終了を止めない。
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable

_hook_dir = os.path.dirname(os.path.abspath(__file__))
if _hook_dir not in sys.path:
    sys.path.insert(0, _hook_dir)

_orchestra_dir = os.environ.get("AI_ORCHESTRA_DIR", "")
if _orchestra_dir:
    _core_hooks = os.path.join(_orchestra_dir, "packages", "core", "hooks")
    if os.path.isdir(_core_hooks) and _core_hooks not in sys.path:
        sys.path.insert(0, _core_hooks)

try:
    from hook_common import read_hook_input, safe_hook_execution
    from quality_gate_config import load_quality_gates_config, resolve_quality_gate_enabled
except ImportError:  # pragma: no cover - core 未導入時も hook でセッションを壊さない
    import functools

    def read_hook_input() -> dict:
        try:
            data = json.loads(sys.stdin.read())
            return data if isinstance(data, dict) else {}
        except (ValueError, OSError):
            return {}

    def load_quality_gates_config(_project_dir: str) -> dict:
        return {}

    def resolve_quality_gate_enabled(quality_gate: dict) -> bool:
        return bool(quality_gate.get("enabled", True))

    def safe_hook_execution(func: Callable[[], None]) -> Callable[[], None]:
        @functools.wraps(func)
        def wrapper() -> None:
            try:
                func()
            except Exception:
                print("Hook error (final-text-enforcer)", file=sys.stderr)
                sys.exit(0)

        return wrapper


try:
    from context_store import get_project_dir
except ImportError:  # pragma: no cover - 既存 Stop hook と同じ未導入時の解決

    def get_project_dir(data: dict) -> str:
        return data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


try:
    from suggestion_common import is_subagent_context
except ImportError:  # pragma: no cover - 共通判定が未導入でも同じ抑制条件を保つ

    def is_subagent_context(payload: dict) -> bool:
        agent_id = payload.get("agent_id")
        return isinstance(agent_id, str) and bool(agent_id.strip())


# tool_result が数 KiB を超える場合にも、一定量の末尾だけで判定する。
TAIL_READ_BYTES = 64 * 1024
BLOCK_REASON = (
    "最後の assistant メッセージにテキストがありません。"
    "端末に最後のテキストが表示されないことがあるため、"
    "結果の要約を最後のテキストとして出してから終了してください。"
)


def _read_tail_lines(path: str) -> list[str] | None:
    try:
        with open(path, "rb") as stream:
            size = stream.seek(0, os.SEEK_END)
            offset = max(0, size - TAIL_READ_BYTES)
            stream.seek(offset)
            tail = stream.read(TAIL_READ_BYTES)
        if offset:
            # 途中から始まる JSON や UTF-8 文字を解析対象にしない。
            tail = tail.partition(b"\n")[2]
        return tail.decode("utf-8", errors="replace").splitlines()
    except (OSError, ValueError):
        # 読み取りに失敗しただけでモデルの終了を妨げない。
        return None


def _find_last_assistant_entry(lines: list[str]) -> dict | None:
    entries = []
    for line in reversed(lines):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            return None
        if not isinstance(entry, dict):
            return None
        if entry.get("isSidechain") is True or entry.get("type") not in ("user", "assistant"):
            continue
        message = entry.get("message")
        if not isinstance(message, dict):
            return None
        content = message.get("content")
        if not isinstance(content, (str, list)):
            return None
        if isinstance(content, list):
            for block in content:
                if not isinstance(block, dict) or not isinstance(block.get("type"), str):
                    return None
                if block["type"] == "text" and not isinstance(block.get("text"), str):
                    return None
        entries.append(entry)

    # assistant より前の行も形式検証し、壊れた transcript を根拠に block しない。
    for entry in entries:
        if entry["type"] == "assistant":
            return entry
        content = entry["message"]["content"]
        if (
            isinstance(content, list)
            and content
            and all(block["type"] == "tool_result" for block in content)
        ):
            continue
        return None
    return None


def _has_non_empty_text(entry: dict) -> bool:
    content = entry["message"]["content"]
    if isinstance(content, str):
        return bool(content.strip())
    return any(block["type"] == "text" and bool(block["text"].strip()) for block in content)


@safe_hook_execution
def main() -> None:
    data = read_hook_input()
    if not isinstance(data, dict) or data.get("stop_hook_active") is True:
        return
    if is_subagent_context(data):
        return

    project_dir = get_project_dir(data)
    config = load_quality_gates_config(project_dir)
    features = config.get("features", {})
    # 設定が未同期・想定外の形なら、既存 quality_gate と同じ既定オンにする。
    if not isinstance(features, dict):
        features = {}
    quality_gate = features.get("quality_gate", {})
    if not isinstance(quality_gate, dict):
        quality_gate = {}
    if not resolve_quality_gate_enabled(quality_gate):
        return
    feature = features.get("final_text_enforcer", {})
    if not isinstance(feature, dict):
        feature = {}
    if not feature.get("enabled", True):
        return

    path = data.get("transcript_path")
    if not isinstance(path, str) or not path.strip():
        return
    lines = _read_tail_lines(path)
    if lines is None:
        return
    entry = _find_last_assistant_entry(lines)
    if entry is not None and not _has_non_empty_text(entry):
        print(json.dumps({"decision": "block", "reason": BLOCK_REASON}, ensure_ascii=False))


if __name__ == "__main__":
    main()
