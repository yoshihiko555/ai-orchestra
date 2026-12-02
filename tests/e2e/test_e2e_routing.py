"""E2E テスト: エージェントルーティング。

テスト計画 e2e-test-plan.md セクション 8 に対応。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

from tests.conftest import REPO_ROOT, run_orchex, run_session_start
from tests.module_loader import load_module

AGENT_ROUTER = REPO_ROOT / "packages" / "agent-routing" / "hooks" / "agent-router.py"
hook_common = load_module("e2e_routing_hook_common", "packages/core/hooks/hook_common.py")


def _run_router(message: str, project: Path) -> str:
    """agent-router.py を実行して stdout を返す。"""
    payload = json.dumps({"hook_type": "UserPromptSubmit", "prompt": message})
    result = subprocess.run(
        [sys.executable, str(AGENT_ROUTER)],
        input=payload,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "AI_ORCHESTRA_DIR": str(REPO_ROOT),
            "CLAUDE_PROJECT_DIR": str(project),
        },
    )
    return result.stdout


def _setup_with_routing(project: Path) -> None:
    run_orchex("setup", "essential", project=project)
    run_session_start(project, "init")


class TestAgentRouting:
    """8. エージェントルーティング"""

    def test_japanese_prompt_routing(self, e2e_project: Path) -> None:
        """#62: 日本語プロンプトでエージェント提案"""
        _setup_with_routing(e2e_project)
        output = _run_router("Pythonでバックエンド実装して", e2e_project)
        assert "Agent Routing" in output or "backend-python-dev" in output

    def test_english_research_prompt_suggests_antigravity_researcher(
        self, e2e_project: Path
    ) -> None:
        _setup_with_routing(e2e_project)
        output = _run_router("research the latest React documentation", e2e_project)
        context = json.loads(output)["hookSpecificOutput"]["additionalContext"]
        routing, call = context.splitlines()
        assert routing.startswith("[Agent Routing]")
        assert "`researcher` (tool: antigravity)" in routing
        assert call == 'Task(subagent_type="researcher", prompt="...")'

    def test_local_antigravity_disable_suggests_direct_researcher(self, e2e_project: Path) -> None:
        _setup_with_routing(e2e_project)
        config_dir = e2e_project / ".claude/config/agent-routing"
        (config_dir / "cli-tools.local.yaml").write_text(
            "antigravity:\n  enabled: false\n", encoding="utf-8"
        )

        output = _run_router("research the latest React documentation", e2e_project)
        context = json.loads(output)["hookSpecificOutput"]["additionalContext"]
        routing, call = context.splitlines()
        assert routing.startswith("[Agent Routing]")
        assert "`researcher` (tool: claude-direct)" in routing
        assert call == 'Task(subagent_type="researcher", prompt="...")'

    def test_installed_repository_agents_use_repo_reader_when_selected_in_local(
        self, e2e_project: Path
    ) -> None:
        _setup_with_routing(e2e_project)
        config_dir = e2e_project / ".claude/config/agent-routing"
        config = yaml.safe_load((config_dir / "cli-tools.yaml").read_text(encoding="utf-8"))
        agents = ("spec-reviewer", "reverse-coordinator")
        for agent in agents:
            assert config["agents"][agent]["tool"] == "antigravity"
            assert "api_profile" not in config["agents"][agent]

        (config_dir / "cli-tools.local.yaml").write_text(
            yaml.safe_dump(
                {
                    "agents": {
                        agent: {"tool": "api", "api_profile": "repo-reader"} for agent in agents
                    }
                }
            ),
            encoding="utf-8",
        )

        config = hook_common.load_cli_tools_config(str(e2e_project))
        for agent in agents:
            assert config["agents"][agent]["tool"] == "api"
            assert config["agents"][agent]["api_profile"] == "repo-reader"
        assert config["api"]["profiles"]["repo-reader"]["provider"] == "gemini"
        assert config["api"]["profiles"]["repo-reader"]["tools"]["repo_read"] is True

    def test_tool_codex_routing(self, e2e_project: Path) -> None:
        """#65: tool: codex のエージェントをサブエージェントとして提案する。"""
        _setup_with_routing(e2e_project)
        run_orchex("install", "codex-suggestions", project=e2e_project)
        output = _run_router("Pythonでバックエンド実装して", e2e_project)
        context = json.loads(output)["hookSpecificOutput"]["additionalContext"]
        assert "[Agent Routing] 'Python' → `backend-python-dev` (tool: codex):" in context
        assert 'Task(subagent_type="backend-python-dev", prompt="...")' in context
        assert "[Codex CLI]" not in context
        assert "codex exec" not in context

    def test_tool_claude_direct_routing(self, e2e_project: Path) -> None:
        """#66: tool: claude-direct のエージェント（architect）は外部 CLI 実行コマンドを提案しない"""
        _setup_with_routing(e2e_project)
        output = _run_router("アーキテクチャを設計して", e2e_project)
        assert "codex exec" not in output

    def test_codex_disabled_suppresses_codex(self, e2e_project: Path) -> None:
        """#67: codex.enabled: false の場合は claude-direct にフォールバックする。"""
        _setup_with_routing(e2e_project)
        config_dir = e2e_project / ".claude" / "config" / "agent-routing"
        config_dir.mkdir(parents=True, exist_ok=True)
        (config_dir / "cli-tools.local.yaml").write_text(
            "codex:\n  enabled: false\n", encoding="utf-8"
        )
        output = _run_router("Pythonでバックエンド実装して", e2e_project)
        assert "`backend-python-dev` (tool: claude-direct)" in output
        assert "codex exec" not in output
