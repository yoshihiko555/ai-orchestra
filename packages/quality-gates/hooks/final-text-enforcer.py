#!/usr/bin/env python3
"""Stop hook: last_assistant_message が空文字・空白だけなら出力を促す。

transcript は読まず、本文をログ・stderr・出力・状態ファイルに残さない。
再入・サブエージェント・無効化・キー欠落・文字列以外では終了を止めない。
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


BLOCK_REASON = (
    "最後の assistant メッセージにテキストがありません。"
    "端末に最後のテキストが表示されないことがあるため、"
    "結果の要約を最後のテキストとして出してから終了してください。"
)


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

    message = data.get("last_assistant_message")
    if isinstance(message, str) and not message.strip():
        print(json.dumps({"decision": "block", "reason": BLOCK_REASON}, ensure_ascii=False))


if __name__ == "__main__":
    main()
