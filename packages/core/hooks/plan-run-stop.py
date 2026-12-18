#!/usr/bin/env python3
"""Stop hook で対象の plan を確認し、進みがある間は続行を促す。"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import secrets
import stat
import sys
from contextlib import suppress
from pathlib import Path
from types import ModuleType

# hook の書き込みを印に限るため、共通モジュールのキャッシュ作成を抑える。
sys.dont_write_bytecode = True

try:
    from ac_parser import ac_checkbox_line_indices, classify_checkbox_line
    from context_store import get_project_dir
    from hook_common import (
        _find_local_config_path,
        deep_merge,
        find_package_config,
        open_directory_nofollow,
        read_hook_input,
        read_regular_file_bytes,
        safe_hook_execution,
    )
except Exception:
    # インストールが壊れているか不完全でも、セッションを止めない。
    sys.exit(0)

MARKER_DIRECTORY = (".claude", "state", "plan-run")
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,128}")
SLUG_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]*")
MAX_MARKER_BYTES = 64 * 1024
MAX_TASK_LENGTH = 200
TASK_MEMORY_CONFIG = "task-memory.yaml"


def _load_plan_parser() -> ModuleType:
    path = Path(__file__).resolve().with_name("load-task-state.py")
    spec = importlib.util.spec_from_file_location("plan_run_load_task_state", path)
    if spec is None or spec.loader is None:
        raise ImportError("load-task-state.py を読み込めません")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read_config(path: str) -> dict:
    import yaml

    config_path = Path(path)
    if not stat.S_ISREG(config_path.stat().st_mode):
        raise ValueError("task-memory の設定は通常ファイルである必要があります")
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if config is None:
        return {}
    if not isinstance(config, dict):
        raise ValueError("task-memory の設定はマッピングである必要があります")
    return config


def _load_config(project_dir: str) -> dict:
    """SessionStart と同じ設定ファイルを、読み込みエラーを伝播させて読む。"""
    base_path = find_package_config("core", TASK_MEMORY_CONFIG, project_dir)
    if not base_path:
        return {}
    base = _read_config(base_path)
    local_path = _find_local_config_path("core", TASK_MEMORY_CONFIG, project_dir, base_path)
    with suppress(FileNotFoundError):
        return deep_merge(base, _read_config(local_path))
    return base


def _read_marker(directory_fd: int, name: str) -> dict:
    try:
        marker = json.loads(read_regular_file_bytes(directory_fd, name, MAX_MARKER_BYTES))
    except (OSError, ValueError):
        return {}
    return marker if isinstance(marker, dict) else {}


def _write_progress(directory_fd: int, name: str, slug: str, progress: int) -> None:
    temporary_name = f".{secrets.token_hex()}.tmp"
    file_fd = os.open(
        temporary_name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
        0o600,
        dir_fd=directory_fd,
    )
    try:
        with os.fdopen(file_fd, "w", encoding="utf-8") as stream:
            json.dump({"slug": slug, "progress": progress}, stream)
        os.replace(temporary_name, name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
    except BaseException:
        with suppress(OSError):
            os.unlink(temporary_name, dir_fd=directory_fd)
        raise


def _remove_marker(directory_fd: int, name: str) -> None:
    with suppress(OSError):
        os.unlink(name, dir_fd=directory_fd)


def _block_reason(
    slug: str,
    tasks: dict[str, list[dict[str, str | None]]],
    unchecked_ac: int,
    unclosed_fence: bool,
) -> str:
    lines = [
        f"[plan-run] {slug} は未完了です。",
        f"TODO {len(tasks['TODO'])} / WIP {len(tasks['WIP'])} / blocked {len(tasks['blocked'])}。"
        f"未チェックの AC は {unchecked_ac} 件です。",
    ]
    next_tasks = tasks["WIP"] or tasks["TODO"]
    if next_tasks:
        task = " ".join((next_tasks[0]["task"] or "").split())[:MAX_TASK_LENGTH]
        lines.append(f"次のタスクは「{task}」です。")
    elif tasks["done"] and not tasks["blocked"] and unchecked_ac:
        lines.append("タスクはすべて完了し、未チェックの受け入れ条件が残っています。")
    if unclosed_fence:
        lines.append("コードフェンスが閉じていません。閉じてから残りを確認してください。")
    lines.append("人の判断や確認が必要なタスクは `cc:blocked` にして理由を書き、停止してください。")
    lines.append("plan の続行を止めるには `/plan-run stop` を実行してください。")
    return "\n".join(lines)


def _check_plan(project_dir: str, directory_fd: int, marker_name: str) -> None:
    marker = _read_marker(directory_fd, marker_name)
    slug = marker.get("slug")
    if not isinstance(slug, str) or not SLUG_PATTERN.fullmatch(slug):
        return

    parser = _load_plan_parser()
    plans, _ = parser.collect_plans(project_dir, _load_config(project_dir))
    plan = next((plan for plan in plans if plan["slug"] == slug), None)
    if plan is None:
        # lstat でリンク自体の存在を確認し、アクセス失敗時も印を残す。
        try:
            (Path(project_dir) / parser.PLANS_DIR / f"{slug}.md").lstat()
        except (FileNotFoundError, NotADirectoryError):
            _remove_marker(directory_fd, marker_name)
        return

    tasks = plan["tasks"]
    lines = plan["path"].read_text(encoding="utf-8").splitlines()
    if plan["complete"]:
        _remove_marker(directory_fd, marker_name)
        message = f"[plan-run] {slug} は完了しました（タスクと受け入れ条件がすべて完了）。"
        print(json.dumps({"systemMessage": message}, ensure_ascii=False))
        return

    unclosed_fence = parser.has_unclosed_fence(lines)
    no_tasks = not any(tasks.values())
    only_blocked_remaining = bool(tasks["blocked"]) and not (tasks["TODO"] or tasks["WIP"])
    if not unclosed_fence and (no_tasks or only_blocked_remaining):
        return

    ac_states = [
        classify_checkbox_line(lines[index].strip())
        for index in ac_checkbox_line_indices(lines, parser.structural_exclusions(lines))
    ]
    current = len(tasks["done"]) + ac_states.count("checked")
    previous = marker.get("progress")
    if type(previous) is int and current == previous:
        return
    _write_progress(directory_fd, marker_name, slug, current)
    if type(previous) is int and current < previous:
        return

    reason = _block_reason(slug, tasks, ac_states.count("unchecked"), unclosed_fence)
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))


@safe_hook_execution
def main() -> None:
    data = read_hook_input()
    if not isinstance(data, dict):
        return
    agent_id = data.get("agent_id")
    if isinstance(agent_id, str) and agent_id:
        return
    session_id = data.get("session_id")
    if not isinstance(session_id, str) or not SESSION_ID_PATTERN.fullmatch(session_id):
        return

    project_dir = get_project_dir(data)
    with suppress(OSError), open_directory_nofollow(project_dir, MARKER_DIRECTORY) as directory_fd:
        _check_plan(project_dir, directory_fd, f"{session_id}.json")


if __name__ == "__main__":
    main()
