"""廃止済み CLI の設定を router が直接実行の経路へ解決することを検証する。"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest
import yaml

from tests.module_loader import REPO_ROOT, load_module

sys.path.insert(0, str(REPO_ROOT / "packages" / "core" / "hooks"))
sys.path.insert(0, str(REPO_ROOT / "packages" / "agent-routing" / "hooks"))
route_config = load_module(
    "route_config_compatibility", "packages/agent-routing/hooks/route_config.py"
)
agent_router = load_module(
    "agent_router_compatibility", "packages/agent-routing/hooks/agent-router.py"
)


def test_legacy_gemini_tool_alias_belongs_to_direct_execution() -> None:
    config = {
        "gemini": {"enabled": True},
        "agents": {"researcher": {"tool": "gemini"}},
    }

    aliases = route_config.build_aliases(config)

    assert "task:researcher" in aliases["claude-direct"]
    assert "task:researcher" not in aliases["antigravity"]
    assert "gemini" not in aliases
    assert route_config.get_agent_tool("researcher", config) == "claude-direct"


@pytest.mark.parametrize(
    ("antigravity", "agy_available"),
    [
        ({}, True),
        ({"enabled": False}, False),
        ({"flags": "--dangerously-skip-permissions"}, False),
    ],
    ids=["enabled-by-default", "disabled", "invalid"],
)
@pytest.mark.parametrize("codex_enabled", [True, False])
def test_aliases_include_only_available_cli_routes(
    antigravity: dict, agy_available: bool, codex_enabled: bool
) -> None:
    config = {
        "codex": {"enabled": codex_enabled},
        "antigravity": antigravity,
        "agents": {"general-purpose": {"tool": "auto"}, "researcher": {"tool": "antigravity"}},
    }

    aliases = route_config.build_aliases(config)

    expected = {"task:general-purpose"}
    if codex_enabled:
        expected.add("bash:codex")
    if agy_available:
        expected.add("bash:agy")
        assert set(aliases["antigravity"]) == {"bash:agy", "task:researcher"}
        assert "task:researcher" not in aliases["claude-direct"]
    else:
        assert aliases["antigravity"] == []
        assert "task:researcher" in aliases["claude-direct"]
    assert set(aliases["auto"]) == expected


@pytest.mark.parametrize(
    ("configured_tool", "expected_tool"),
    [("gemini", "claude-direct"), ("antigravity", "antigravity")],
)
def test_router_local_tool_override_warns_only_for_legacy_gemini(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, configured_tool: str, expected_tool: str
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    config_dir = tmp_path / ".claude" / "config" / "agent-routing"
    config_dir.mkdir(parents=True)
    (config_dir / "cli-tools.yaml").write_text(
        yaml.safe_dump(
            {"router": {"engine": "keyword"}, "agents": {"researcher": {"tool": "claude-direct"}}}
        ),
        encoding="utf-8",
    )
    (config_dir / "cli-tools.local.yaml").write_text(
        yaml.safe_dump(
            {
                configured_tool: {"enabled": True},
                "agents": {"researcher": {"tool": configured_tool}},
            }
        ),
        encoding="utf-8",
    )
    output = io.StringIO()
    monkeypatch.setattr(
        sys,
        "stdin",
        io.StringIO(
            json.dumps({"prompt": "最新のライブラリを調べてください", "cwd": str(tmp_path)})
        ),
    )
    monkeypatch.setattr(sys, "stdout", output)

    with pytest.raises(SystemExit) as exited:
        agent_router.main()

    assert exited.value.code == 0
    context = json.loads(output.getvalue())["hookSpecificOutput"]["additionalContext"]
    *warnings, routing_line, call = (line for line in context.splitlines() if line)
    assert routing_line.startswith("[Agent Routing]")
    assert f"`researcher` (tool: {expected_tool})" in routing_line
    assert call == 'Task(subagent_type="researcher", prompt="...")'
    if configured_tool == "gemini":
        assert len(warnings) == 2
        assert any("agents.researcher.tool (gemini)" in warning for warning in warnings)
        assert all("gemini is treated as claude-direct" in warning for warning in warnings)
        assert all("cli-tools.local.yaml" in warning for warning in warnings)
    else:
        assert warnings == []
    assert "agy -p" not in context
    assert "codex exec" not in context
