"""plan-run Stop hook の実プロセスでの入出力と副作用を検証する。"""

from __future__ import annotations

import ast
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
HOOK = REPO_ROOT / "packages/core/hooks/plan-run-stop.py"
SESSION_ID = "Session_01-stop"
SLUG = "target-plan"
MARKER_PATH = Path(f".claude/state/plan-run/{SESSION_ID}.json")
TODO = "- `cc:TODO` 次の作業\n"
DONE = "- `cc:done` 終えた作業\n"
BLOCKED = "- `cc:blocked` 承認待ち — 理由: 方針の確認\n"
UNCHECKED_AC = "#### Acceptance Criteria\n- [ ] 動作を確認する\n"
COMPLETE_MESSAGE = {
    "systemMessage": f"[plan-run] {SLUG} は完了しました（タスクと受け入れ条件がすべて完了）。"
}


def _write_plan(project: Path, body: str, slug: str = SLUG) -> Path:
    plan = project / ".claude" / "plans" / f"{slug}.md"
    plan.parent.mkdir(parents=True, exist_ok=True)
    plan.write_text(f"## Project: {slug}\n### Phase 1\n{body}", encoding="utf-8")
    return plan


@pytest.fixture
def marker(tmp_path: Path) -> Path:
    path = tmp_path / MARKER_PATH
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"slug": SLUG}), encoding="utf-8")
    return path


@pytest.fixture(params=[True, False, None], ids=["active", "inactive", "absent"])
def stop_fields(request: pytest.FixtureRequest) -> dict:
    return {} if request.param is None else {"stop_hook_active": request.param}


def _plan_bytes(project: Path) -> dict[Path, bytes]:
    contents = {}
    for path in (project / ".claude" / "plans").glob("*.md"):
        with suppress(PermissionError):
            if not path.is_symlink() and path.is_file():
                contents[path] = path.read_bytes()
    return contents


def _run_hook(project: Path, *, stdin: str | None = None, **fields: object) -> dict | None:
    if stdin is None:
        stdin = json.dumps({"cwd": str(project), "session_id": SESSION_ID, **fields})
    env = {**os.environ, "AI_ORCHESTRA_DIR": str(REPO_ROOT)}
    env.pop("CLAUDE_PROJECT_DIR", None)
    before_plans = _plan_bytes(project)
    before_paths = set(project.rglob("*")) - {project / MARKER_PATH}
    result = subprocess.run(
        [sys.executable, str(HOOK)],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert _plan_bytes(project) == before_plans
    assert set(project.rglob("*")) - {project / MARKER_PATH} == before_paths
    if result.stdout == "":
        return None
    output = json.loads(result.stdout)
    assert isinstance(output, dict)
    return output


def _assert_block(output: dict | None, marker: Path, progress: int) -> str:
    assert output is not None
    assert output.keys() == {"decision", "reason"}
    assert output["decision"] == "block"
    assert json.loads(marker.read_bytes()) == {"slug": SLUG, "progress": progress}
    return output["reason"]


@contextmanager
def _restrict_permissions(path: Path, mode: int, access: int) -> Iterator[None]:
    original_mode = stat.S_IMODE(path.stat().st_mode)
    path.chmod(mode)
    try:
        if os.access(path, access):
            pytest.skip("この環境では chmod でアクセスを制限できません")
        yield
    finally:
        path.chmod(original_mode)


def test_no_marker_does_not_create_state(tmp_path: Path) -> None:
    _write_plan(tmp_path, TODO)
    assert _run_hook(tmp_path) is None
    assert not (tmp_path / MARKER_PATH).parent.exists()


@pytest.mark.parametrize("raises", [False, True], ids=["missing", "raises"])
def test_import_failure_keeps_marker(tmp_path: Path, marker: Path, raises: bool) -> None:
    _write_plan(tmp_path, TODO)
    before = marker.read_bytes()
    hooks_dir = tmp_path / "hooks"
    hooks_dir.mkdir()
    hook = hooks_dir / HOOK.name
    shutil.copyfile(HOOK, hook)
    if raises:
        for name in ("ac_parser.py", "context_store.py"):
            shutil.copyfile(HOOK.parent / name, hooks_dir / name)
        (hooks_dir / "hook_common.py").write_text('raise RuntimeError("boom")\n', encoding="utf-8")

    env = {**os.environ, "AI_ORCHESTRA_DIR": str(REPO_ROOT)}
    env.pop("CLAUDE_PROJECT_DIR", None)
    env.pop("PYTHONPATH", None)
    result = subprocess.run(
        [sys.executable, str(hook)],
        input=json.dumps({"cwd": str(tmp_path), "session_id": SESSION_ID}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert marker.read_bytes() == before


@pytest.mark.parametrize("session_id", ["../x", "x/y", "..", "日本語", "", "a" * 129, 42, None])
def test_invalid_session_id_keeps_markers(tmp_path: Path, marker: Path, session_id: object) -> None:
    _write_plan(tmp_path, TODO)
    before = marker.read_bytes()
    traversal_target = marker.parent.parent / "x.json"
    traversal_target.write_bytes(before)
    assert _run_hook(tmp_path, session_id=session_id) is None
    assert marker.read_bytes() == traversal_target.read_bytes() == before


def test_missing_session_id_keeps_marker(tmp_path: Path, marker: Path) -> None:
    _write_plan(tmp_path, TODO)
    before = marker.read_bytes()
    assert _run_hook(tmp_path, stdin=json.dumps({"cwd": str(tmp_path)})) is None
    assert marker.read_bytes() == before


@pytest.mark.parametrize("contents", [b"{", b"[]", b"null", b"{}", b'{"slug":12}'])
def test_invalid_marker_json_kept(tmp_path: Path, marker: Path, contents: bytes) -> None:
    _write_plan(tmp_path, TODO)
    marker.write_bytes(contents)
    assert _run_hook(tmp_path) is None
    assert marker.read_bytes() == contents


@pytest.mark.parametrize("slug", ["../target-plan", "Target", "-target", "target_plan", "a\n"])
def test_invalid_marker_slug_kept(tmp_path: Path, marker: Path, slug: str) -> None:
    before = json.dumps({"slug": slug}).encode()
    marker.write_bytes(before)
    assert _run_hook(tmp_path) is None
    assert marker.read_bytes() == before


def test_oversized_marker_kept(tmp_path: Path, marker: Path) -> None:
    _write_plan(tmp_path, TODO)
    before = marker.read_bytes() + b" " * (64 * 1024)
    marker.write_bytes(before)
    assert _run_hook(tmp_path) is None
    assert marker.read_bytes() == before


def test_symlink_marker_kept(tmp_path: Path, marker: Path) -> None:
    _write_plan(tmp_path, TODO)
    before = marker.read_bytes()
    target = tmp_path / "linked-marker.json"
    marker.rename(target)
    marker.symlink_to(target)
    assert _run_hook(tmp_path) is None
    assert marker.is_symlink() and target.read_bytes() == before


@pytest.mark.parametrize("ancestor", [".claude", ".claude/state", ".claude/state/plan-run"])
def test_marker_with_symlink_ancestor_kept(tmp_path: Path, marker: Path, ancestor: str) -> None:
    _write_plan(tmp_path, TODO)
    before = marker.read_bytes()
    path = tmp_path / ancestor
    target = tmp_path / "linked-directory"
    path.rename(target)
    path.symlink_to(target, target_is_directory=True)
    assert _run_hook(tmp_path) is None
    assert path.is_symlink() and marker.read_bytes() == before


def test_non_regular_marker_kept(tmp_path: Path, marker: Path) -> None:
    _write_plan(tmp_path, TODO)
    marker.unlink()
    os.mkfifo(marker)
    assert _run_hook(tmp_path) is None
    assert marker.is_fifo()


@pytest.mark.parametrize("agent_id", ["agent-1", " "])
def test_subagent_keeps_marker(tmp_path: Path, marker: Path, agent_id: str) -> None:
    _write_plan(tmp_path, TODO)
    before = marker.read_bytes()
    assert _run_hook(tmp_path, agent_id=agent_id) is None
    assert marker.read_bytes() == before


def test_todo_blocks_with_reason(tmp_path: Path, marker: Path) -> None:
    _write_plan(tmp_path, TODO + "- `cc:TODO` 二番目の作業\n" + UNCHECKED_AC)
    reason = _assert_block(_run_hook(tmp_path, agent_id=""), marker, 0)
    for text in (
        SLUG,
        "TODO 2 / WIP 0 / blocked 0",
        "未チェックの AC は 1 件",
        "次の作業",
        "cc:blocked",
        "理由を書き、停止",
        "/plan-run stop",
    ):
        assert text in reason
    assert "二番目の作業" not in reason


def test_first_wip_is_preferred_and_shortened(tmp_path: Path, marker: Path) -> None:
    _write_plan(
        tmp_path, TODO + f"- `cc:WIP` 優先\t  作業{'長' * 210}末尾\n- `cc:WIP` 二番目の作業\n"
    )
    reason = _assert_block(_run_hook(tmp_path), marker, 0)
    assert "TODO 1 / WIP 2 / blocked 0" in reason
    assert "優先 作業" in reason
    assert all(text not in reason for text in ("次の作業", "二番目の作業", "末尾"))


def test_done_tasks_with_unchecked_ac_block(tmp_path: Path, marker: Path) -> None:
    _write_plan(
        tmp_path,
        DONE + UNCHECKED_AC + "- [X] 確認済み\n<!--\n- [ ] コメント内\n-->\n"
        "```md\n- [x] コード内\n- [ ] コード内\n```\n"
        "#### Notes\n- [ ] AC 節の外\n- [x] AC 節の外\n",
    )
    reason = _assert_block(_run_hook(tmp_path), marker, 2)
    assert "TODO 0 / WIP 0 / blocked 0" in reason
    assert "未チェックの AC は 1 件" in reason
    assert "タスクはすべて完了し、未チェックの受け入れ条件が残っています" in reason


@pytest.mark.parametrize("state", ["TODO", "WIP"])
def test_blocked_with_actionable_tasks_blocks(tmp_path: Path, marker: Path, state: str) -> None:
    _write_plan(tmp_path, BLOCKED + TODO.replace("TODO", state))
    reason = _assert_block(_run_hook(tmp_path), marker, 0)
    assert "blocked 1" in reason and "次の作業" in reason


@pytest.mark.parametrize("visible", ["", BLOCKED, DONE], ids=["none", "blocked", "done"])
def test_unclosed_fence_blocks_regardless_of_visible_tasks(
    tmp_path: Path, marker: Path, visible: str
) -> None:
    _write_plan(tmp_path, visible + "```md\n" + TODO)
    reason = _assert_block(_run_hook(tmp_path), marker, int(visible == DONE))
    assert "コードフェンスが閉じていません" in reason
    assert "TODO 0 / WIP 0" in reason


@pytest.mark.parametrize("other_plan", [False, True])
def test_complete_target_removes_marker(tmp_path: Path, marker: Path, other_plan: bool) -> None:
    _write_plan(tmp_path, DONE + UNCHECKED_AC.replace("[ ]", "[x]"))
    if other_plan:
        _write_plan(tmp_path, TODO.replace("TODO", "WIP"), slug="other-plan")
    assert _run_hook(tmp_path) == COMPLETE_MESSAGE
    assert not marker.exists()


@pytest.mark.parametrize("body", [DONE + BLOCKED, DONE + BLOCKED + UNCHECKED_AC, UNCHECKED_AC])
def test_blocked_only_or_zero_tasks_keeps_marker(tmp_path: Path, marker: Path, body: str) -> None:
    _write_plan(tmp_path, body)
    before = marker.read_bytes()
    assert _run_hook(tmp_path) is None
    assert marker.read_bytes() == before


def test_missing_target_removes_only_its_marker(tmp_path: Path, marker: Path) -> None:
    _write_plan(tmp_path, TODO, slug="other-plan")
    other_marker = marker.with_name("other-session.json")
    other_marker.write_text('{"slug":"other-plan"}', encoding="utf-8")
    assert _run_hook(tmp_path) is None
    assert not marker.exists()
    assert other_marker.read_text(encoding="utf-8") == '{"slug":"other-plan"}'


def test_plans_path_is_regular_file_removes_marker(tmp_path: Path, marker: Path) -> None:
    (tmp_path / ".claude" / "plans").write_text("", encoding="utf-8")
    assert _run_hook(tmp_path) is None
    assert not marker.exists()


@pytest.mark.parametrize("kind", ["symlink", "dangling-symlink", "non-utf8", "directory"])
def test_existing_uncollectable_target_keeps_marker(
    tmp_path: Path, marker: Path, kind: str
) -> None:
    plan = _write_plan(tmp_path, TODO)
    if kind == "non-utf8":
        plan.write_bytes(b"\xff")
    else:
        plan.unlink()
        if kind == "directory":
            plan.mkdir()
        else:
            target = tmp_path / "linked-plan.md"
            if kind == "symlink":
                target.write_text(TODO, encoding="utf-8")
            plan.symlink_to(target)
    before = marker.read_bytes()
    assert _run_hook(tmp_path) is None
    assert marker.read_bytes() == before


def test_unreadable_plan_keeps_marker(tmp_path: Path, marker: Path) -> None:
    plan = _write_plan(tmp_path, TODO)
    before = marker.read_bytes()
    with _restrict_permissions(plan, 0o000, os.R_OK):
        assert _run_hook(tmp_path) is None
    assert marker.read_bytes() == before


def test_inaccessible_plans_directory_keeps_marker(tmp_path: Path, marker: Path) -> None:
    plan = _write_plan(tmp_path, TODO)
    before = marker.read_bytes()
    with _restrict_permissions(plan.parent, 0o600, os.X_OK):
        assert _run_hook(tmp_path) is None
    assert marker.read_bytes() == before


@pytest.mark.parametrize("record", [{}, {"progress": "1"}, {"progress": True}, {"progress": None}])
def test_absent_or_noninteger_progress_blocks(
    tmp_path: Path, marker: Path, stop_fields: dict, record: dict
) -> None:
    _write_plan(tmp_path, TODO)
    marker.write_text(json.dumps({"slug": SLUG, **record}), encoding="utf-8")
    _assert_block(_run_hook(tmp_path, **stop_fields), marker, 0)


@pytest.mark.parametrize("progress_source", ["task", "ac"])
def test_increased_progress_blocks_again(
    tmp_path: Path, marker: Path, stop_fields: dict, progress_source: str
) -> None:
    _write_plan(tmp_path, TODO + TODO + UNCHECKED_AC)
    _assert_block(_run_hook(tmp_path, **stop_fields), marker, 0)
    if progress_source == "task":
        _write_plan(tmp_path, TODO + DONE + UNCHECKED_AC)
    else:
        _write_plan(tmp_path, TODO + TODO + UNCHECKED_AC.replace("[ ]", "[x]"))
    _assert_block(_run_hook(tmp_path, **stop_fields), marker, 1)


@pytest.mark.parametrize("edit", ["notes", "todo-wip-swap"])
def test_equal_progress_keeps_marker_after_plan_edit(
    tmp_path: Path, marker: Path, stop_fields: dict, edit: str
) -> None:
    body = TODO + DONE + UNCHECKED_AC
    _write_plan(tmp_path, body)
    _assert_block(_run_hook(tmp_path, **stop_fields), marker, 1)
    before = marker.read_bytes()
    info = marker.stat()
    assert _run_hook(tmp_path, **stop_fields) is None
    if edit == "notes":
        _write_plan(tmp_path, body + "#### Notes\n- 検討経緯を追記する\n")
    else:
        _write_plan(tmp_path, body.replace("cc:TODO", "cc:WIP"))
    assert _run_hook(tmp_path, **stop_fields) is None
    assert marker.read_bytes() == before
    assert (marker.stat().st_ino, marker.stat().st_mtime_ns) == (info.st_ino, info.st_mtime_ns)


def test_decreased_progress_lowers_record_without_blocking(
    tmp_path: Path, marker: Path, stop_fields: dict
) -> None:
    _write_plan(tmp_path, TODO + DONE)
    _assert_block(_run_hook(tmp_path, **stop_fields), marker, 1)
    _write_plan(tmp_path, TODO + TODO)
    assert _run_hook(tmp_path, **stop_fields) is None
    assert json.loads(marker.read_bytes()) == {"slug": SLUG, "progress": 0}
    _write_plan(tmp_path, TODO + DONE)
    _assert_block(_run_hook(tmp_path, **stop_fields), marker, 1)


@pytest.mark.parametrize("complete", [False, True], ids=["update", "remove"])
def test_marker_write_or_removal_failure_does_not_block(
    tmp_path: Path, marker: Path, complete: bool
) -> None:
    _write_plan(tmp_path, DONE if complete else TODO)
    before = marker.read_bytes()
    with _restrict_permissions(marker.parent, 0o500, os.W_OK):
        assert _run_hook(tmp_path) == (COMPLETE_MESSAGE if complete else None)
    assert marker.read_bytes() == before


@pytest.mark.parametrize("stdin", ["{", "[]"])
def test_bad_stdin_keeps_marker(tmp_path: Path, marker: Path, stdin: str) -> None:
    _write_plan(tmp_path, TODO)
    before = marker.read_bytes()
    assert _run_hook(tmp_path, stdin=stdin) is None
    assert marker.read_bytes() == before


def test_internal_error_keeps_marker(tmp_path: Path, marker: Path) -> None:
    _write_plan(tmp_path, TODO)
    before = marker.read_bytes()
    assert _run_hook(tmp_path, cwd=42) is None
    assert marker.read_bytes() == before


@pytest.mark.parametrize("filename", ["task-memory.yaml", "task-memory.local.yaml"])
@pytest.mark.parametrize("contents", [b"markers: [", b"\xff"])
def test_unreadable_task_memory_config_does_not_block(
    tmp_path: Path, marker: Path, filename: str, contents: bytes
) -> None:
    _write_plan(tmp_path, TODO)
    config = tmp_path / ".claude" / "config" / "core" / filename
    config.parent.mkdir(parents=True)
    config.write_bytes(contents)
    before = marker.read_bytes()
    assert _run_hook(tmp_path) is None
    assert marker.read_bytes() == before
    assert config.read_bytes() == contents


def test_non_regular_local_config_does_not_block(tmp_path: Path, marker: Path) -> None:
    _write_plan(tmp_path, TODO)
    config_dir = tmp_path / ".claude" / "config" / "core"
    config_dir.mkdir(parents=True)
    (config_dir / "task-memory.yaml").write_text("{}", encoding="utf-8")
    local = config_dir / "task-memory.local.yaml"
    os.mkfifo(local)
    before = marker.read_bytes()
    assert _run_hook(tmp_path) is None
    assert marker.read_bytes() == before
    assert local.is_fifo()


def test_task_memory_local_marker_override(tmp_path: Path, marker: Path) -> None:
    _write_plan(tmp_path, "- `plan:next` 上書きした TODO\n")
    config = tmp_path / ".claude" / "config" / "core" / "task-memory.local.yaml"
    config.parent.mkdir(parents=True)
    config.write_text('markers:\n  todo: "plan:next"\n', encoding="utf-8")
    reason = _assert_block(_run_hook(tmp_path), marker, 0)
    assert "TODO 1" in reason and "上書きした TODO" in reason


def test_verify_command_is_not_executed(tmp_path: Path, marker: Path) -> None:
    side_effect = tmp_path / "verified"
    _write_plan(
        tmp_path,
        TODO + f"#### Acceptance Criteria\n- [ ] verify: `touch {shlex.quote(str(side_effect))}`\n",
    )
    _assert_block(_run_hook(tmp_path), marker, 0)
    assert not side_effect.exists()


def test_hook_does_not_import_subprocess() -> None:
    tree = ast.parse(HOOK.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(alias.name != "subprocess" for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.module != "subprocess"
