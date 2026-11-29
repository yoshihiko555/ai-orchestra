"""plan gate hooks のテスト。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.module_loader import REPO_ROOT, load_module

HOOKS_DIR = REPO_ROOT / "packages" / "core" / "hooks"

# hook スクリプト内の `from hook_common import ...` を解決できるようにする
if str(HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIR))

set_plan_gate = load_module("set_plan_gate", "packages/core/hooks/set-plan-gate.py")
clear_plan_gate = load_module("clear_plan_gate", "packages/core/hooks/clear-plan-gate.py")


def _state_dir(project_dir: Path) -> Path:
    return project_dir / ".claude" / "state"


def _gate_path(project_dir: Path) -> Path:
    return _state_dir(project_dir) / "plan-gate.json"


def _write_gate_file(project_dir: Path, *, pending: bool = True, agent: str = "planner") -> Path:
    path = _gate_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"pending": pending, "agent": agent, "set_at": "2026-01-01T00:00:00+00:00"}),
        encoding="utf-8",
    )
    return path


def _run_hook(
    script_name: str, payload: dict[str, Any], project_dir: Path
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["AI_ORCHESTRA_DIR"] = str(REPO_ROOT)
    return subprocess.run(
        [sys.executable, str(HOOKS_DIR / script_name)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        env=env,
        cwd=str(project_dir),
        check=False,
    )


class TestSetPlanGate:
    def test_get_state_dir_returns_expected_path_with_cwd(self, tmp_path: Path) -> None:
        result = set_plan_gate._get_state_dir({"cwd": str(tmp_path)})
        assert result == str(_state_dir(tmp_path))

    def test_get_state_dir_returns_empty_when_cwd_missing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
        assert set_plan_gate._get_state_dir({}) == ""

    def test_subprocess_creates_gate_for_planner(self, tmp_path: Path) -> None:
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": "planner"},
            "tool_response": "## Plan: Feature X\n### Steps\n1. Step A\n2. Step B",
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)
        gate_path = _gate_path(tmp_path)

        assert result.returncode == 0
        assert gate_path.is_file()

        gate_data = json.loads(gate_path.read_text(encoding="utf-8"))
        assert gate_data["pending"] is True
        assert gate_data["agent"] == "planner"
        assert isinstance(gate_data.get("set_at"), str)
        assert gate_data["set_at"]

        output = json.loads(result.stdout)
        context = output["hookSpecificOutput"]["additionalContext"]
        assert "[Plan Gate]" in context

    def test_subprocess_does_not_create_gate_when_response_empty(self, tmp_path: Path) -> None:
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": "planner"},
            "tool_response": "",
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert not _gate_path(tmp_path).exists()

    def test_subprocess_does_not_create_gate_for_async_launch_response(
        self, tmp_path: Path
    ) -> None:
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": "planner"},
            "tool_response": {
                "isAsync": True,
                "status": "async_launched",
                "agentId": "abc123",
            },
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert not _gate_path(tmp_path).exists()

    def test_subprocess_does_not_create_gate_when_response_has_nonzero_exit_code(
        self, tmp_path: Path
    ) -> None:
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": "planner"},
            "tool_response": {"exit_code": 1, "output": "Agent crashed"},
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert not _gate_path(tmp_path).exists()

    def test_subprocess_does_not_create_gate_when_response_has_error_key(
        self, tmp_path: Path
    ) -> None:
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": "planner"},
            "tool_response": {"error": "Agent failed to execute"},
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert not _gate_path(tmp_path).exists()

    def test_subprocess_creates_gate_when_response_is_empty_dict(self, tmp_path: Path) -> None:
        """空 dict は有効なレスポンスとみなし、ゲートを設定する。"""
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": "planner"},
            "tool_response": {},
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert _gate_path(tmp_path).is_file()

    def test_subprocess_creates_gate_when_error_is_null(self, tmp_path: Path) -> None:
        """error=null, exit_code=0 は成功扱いで、ゲートを設定する。"""
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": "planner"},
            "tool_response": {"error": None, "exit_code": 0},
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert _gate_path(tmp_path).is_file()

    def test_subprocess_creates_gate_when_response_contains_error_word_in_text(
        self, tmp_path: Path
    ) -> None:
        """'error handling' のような文字列を含む正常レスポンスではゲートが設定されること。"""
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": "planner"},
            "tool_response": "Plan includes error handling strategy and failed-login recovery",
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert _gate_path(tmp_path).is_file()

    def test_subprocess_does_not_create_gate_for_non_plan_agent(self, tmp_path: Path) -> None:
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": "frontend-dev"},
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert not _gate_path(tmp_path).exists()

    def test_subprocess_does_not_crash_when_subagent_type_is_null(self, tmp_path: Path) -> None:
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": None},
            "tool_response": "## Plan: Feature X",
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert "Traceback" not in result.stderr
        assert not _gate_path(tmp_path).exists()

    def test_subprocess_does_not_crash_when_tool_input_missing(self, tmp_path: Path) -> None:
        payload = {
            "tool_name": "Task",
            "tool_response": "## Plan: Feature X",
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert "Traceback" not in result.stderr
        assert not _gate_path(tmp_path).exists()

    def test_subprocess_does_not_crash_when_tool_input_is_null(self, tmp_path: Path) -> None:
        payload = {
            "tool_name": "Task",
            "tool_input": None,
            "tool_response": "## Plan: Feature X",
            "cwd": str(tmp_path),
        }
        result = _run_hook("set-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert "Traceback" not in result.stderr
        assert not _gate_path(tmp_path).exists()


class TestCheckPlanGate:
    def test_subprocess_allows_non_implementation_agent_when_gate_pending(
        self, tmp_path: Path
    ) -> None:
        _write_gate_file(tmp_path, pending=True, agent="planner")
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": "planner"},
            "cwd": str(tmp_path),
        }
        result = _run_hook("check-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert not result.stdout.strip()
        assert not result.stderr.strip()

    def test_subprocess_does_not_crash_when_subagent_type_is_null(self, tmp_path: Path) -> None:
        _write_gate_file(tmp_path, pending=True, agent="planner")
        payload = {
            "tool_name": "Task",
            "tool_input": {"subagent_type": None},
            "cwd": str(tmp_path),
        }
        result = _run_hook("check-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert "Traceback" not in result.stderr

    def test_subprocess_does_not_crash_when_tool_input_missing(self, tmp_path: Path) -> None:
        _write_gate_file(tmp_path, pending=True, agent="planner")
        payload = {
            "tool_name": "Task",
            "cwd": str(tmp_path),
        }
        result = _run_hook("check-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert "Traceback" not in result.stderr

    def test_subprocess_does_not_crash_when_tool_input_is_null(self, tmp_path: Path) -> None:
        _write_gate_file(tmp_path, pending=True, agent="planner")
        payload = {
            "tool_name": "Task",
            "tool_input": None,
            "cwd": str(tmp_path),
        }
        result = _run_hook("check-plan-gate.py", payload, tmp_path)

        assert result.returncode == 0
        assert "Traceback" not in result.stderr


class TestTopLevelJsonNotDict:
    """stdin のトップレベル JSON が dict でない場合の fail-open 回帰テスト。

    read_hook_input() が dict 以外を返すと呼び出し側の .get() で
    AttributeError となり、safe_hook_execution が握りつぶして exit 0 で
    plan gate が素通りする（fail-open）。dict 正規化後は例外を出さず
    安全に何もしないことを確認する。
    """

    @pytest.mark.parametrize("script_name", ["set-plan-gate.py", "check-plan-gate.py"])
    def test_subprocess_does_not_crash_when_top_level_json_is_list(
        self, script_name: str, tmp_path: Path
    ) -> None:
        env = os.environ.copy()
        env["AI_ORCHESTRA_DIR"] = str(REPO_ROOT)
        result = subprocess.run(
            [sys.executable, str(HOOKS_DIR / script_name)],
            input=json.dumps([1, 2]),
            text=True,
            capture_output=True,
            env=env,
            cwd=str(tmp_path),
            check=False,
        )

        assert result.returncode == 0
        assert "Traceback" not in result.stderr
        assert not _gate_path(tmp_path).exists()


class TestClearPlanGate:
    def test_get_gate_path_returns_expected_path(self, tmp_path: Path) -> None:
        result = clear_plan_gate._get_gate_path({"cwd": str(tmp_path)})
        assert result == str(_gate_path(tmp_path))


def test_pending_plan_gate_blocks_backend_ts_dev(tmp_path: Path) -> None:
    _write_gate_file(tmp_path, pending=True, agent="planner")
    payload = {
        "tool_name": "Agent",
        "tool_input": {"subagent_type": "backend-ts-dev"},
        "cwd": str(tmp_path),
    }
    result = _run_hook("check-plan-gate.py", payload, tmp_path)

    assert result.returncode == 2
    assert "実装エージェント `backend-ts-dev` の呼び出しをブロックしました。" in result.stderr
