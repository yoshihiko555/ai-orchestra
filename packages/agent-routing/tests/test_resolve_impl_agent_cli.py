"""実装担当を解く CLI の出力と編集フックとの一致を検証する。"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests.module_loader import REPO_ROOT, load_module

PACKAGE = REPO_ROOT / "packages/agent-routing"
CLI = PACKAGE / "scripts/resolve_impl_agent.py"
HOOK = PACKAGE / "hooks/impl-routing-guard.py"


@pytest.fixture(autouse=True)
def _isolate_project_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.delenv("ORCHEX_IMPL_ROUTING", raising=False)


def _configure(project: Path, base: dict, local: dict | None = None) -> None:
    config_dir = project / ".claude/config/agent-routing"
    config_dir.mkdir(parents=True)
    (config_dir / "cli-tools.yaml").write_text(yaml.safe_dump(base), encoding="utf-8")
    if local is not None:
        (config_dir / "cli-tools.local.yaml").write_text(yaml.safe_dump(local), encoding="utf-8")


def _install_agents(project: Path, *agents: str) -> Path:
    agents_dir = project / ".claude/agents"
    agents_dir.mkdir(parents=True)
    for agent in agents:
        (agents_dir / f"{agent}.md").touch()
    return agents_dir


def _run_cli(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )


def test_resolve_cli_outputs_tsv_in_input_order_without_orchestra_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("AI_ORCHESTRA_DIR", raising=False)
    _configure(tmp_path, {})

    result = _run_cli(tmp_path, "./src/app.py", "app.go", "app.ts", "tests/test_x.py", "App.tsx")

    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == (
        "./src/app.py\tbackend-python-dev\textensions\t-\n"
        "app.go\tbackend-go-dev\textensions\t-\n"
        "app.ts\tgeneral-purpose\tdefault\t-\n"
        "tests/test_x.py\ttester\ttest_patterns\ttest\n"
        "App.tsx\tfrontend-dev\textensions\t-\n"
    )


def test_resolve_cli_merges_local_paths_and_keeps_explicit_uninstalled_agent(
    tmp_path: Path,
) -> None:
    _configure(
        tmp_path,
        {
            "implementation_routing": {
                "paths": [{"pattern": "server/**", "agent": "general-purpose"}],
                "extensions": {".py": "tester"},
            }
        },
        {
            "implementation_routing": {
                "paths": [{"pattern": "server/**", "agent": "backend-ts-dev"}]
            }
        },
    )
    _install_agents(tmp_path, "general-purpose", "tester")

    result = _run_cli(tmp_path, "server/app.ts", "src/app.py")

    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == (
        "server/app.ts\tbackend-ts-dev\tpaths\t-\nsrc/app.py\ttester\textensions\t-\n"
    )


def test_resolve_cli_marks_test_paths_when_local_paths_select_the_agent(tmp_path: Path) -> None:
    _configure(
        tmp_path,
        {},
        {
            "implementation_routing": {
                "paths": [
                    {"pattern": "web/**/*.test.ts", "agent": "tester"},
                    {"pattern": "web/**", "agent": "frontend-dev"},
                    {"pattern": "server/**", "agent": "backend-ts-dev"},
                ]
            }
        },
    )

    result = _run_cli(
        tmp_path,
        "web/src/lib/a.ts",
        "web/src/lib/a.test.ts",
        "server/app.test.ts",
        "server/README.test.md",
    )

    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == (
        "web/src/lib/a.ts\tfrontend-dev\tpaths\t-\n"
        "web/src/lib/a.test.ts\ttester\tpaths\ttest\n"
        "server/app.test.ts\tbackend-ts-dev\tpaths\ttest\n"
        "server/README.test.md\t-\tnot_code\t-\n"
    )


def test_resolve_cli_marks_test_paths_with_local_test_patterns(tmp_path: Path) -> None:
    _configure(
        tmp_path,
        {},
        {
            "implementation_routing": {
                "test_patterns": ["**/*.itest.ts"],
                "paths": [{"pattern": "server/**", "agent": "backend-ts-dev"}],
            }
        },
    )

    result = _run_cli(
        tmp_path,
        "server/app.itest.ts",
        "server/app.test.ts",
        "src/a.itest.ts",
        "src/a.test.ts",
    )

    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == (
        "server/app.itest.ts\tbackend-ts-dev\tpaths\ttest\n"
        "server/app.test.ts\tbackend-ts-dev\tpaths\t-\n"
        "src/a.itest.ts\ttester\ttest_patterns\ttest\n"
        "src/a.test.ts\tgeneral-purpose\tdefault\t-\n"
    )


def test_resolve_cli_falls_back_when_agent_is_not_installed(tmp_path: Path) -> None:
    _configure(tmp_path, {})
    _install_agents(tmp_path, "general-purpose")

    result = _run_cli(tmp_path, "src/App.tsx", "src/App.test.tsx")

    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == (
        "src/App.tsx\tgeneral-purpose\tnot_installed\t-\n"
        "src/App.test.tsx\tgeneral-purpose\tnot_installed\ttest\n"
    )


def test_resolve_cli_reports_non_targets_and_routes_nonexistent_code(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _configure(project, {})
    outside = tmp_path / "outside.py"
    outside.touch()
    (project / "linked.py").symlink_to(outside)

    result = _run_cli(
        project,
        "README.md",
        ".claude/hooks/x.py",
        "../outside.py",
        "linked.py",
        ".",
        "src/new_module.py",
    )

    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == (
        "README.md\t-\tnot_code\t-\n"
        ".claude/hooks/x.py\t-\tclaude_dir\t-\n"
        "../outside.py\t-\toutside_project\t-\n"
        "linked.py\t-\toutside_project\t-\n"
        ".\t-\tnot_code\t-\n"
        "src/new_module.py\tbackend-python-dev\textensions\t-\n"
    )


def test_resolve_cli_matches_hook_agent_and_reason_for_every_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AI_ORCHESTRA_DIR", str(REPO_ROOT))
    monkeypatch.syspath_prepend(str(HOOK.parent))
    guard = load_module("resolve_cli_guard", str(HOOK.relative_to(REPO_ROOT)))
    max_direct_lines = 2
    _configure(
        tmp_path,
        {
            "implementation_routing": {
                "max_direct_lines": max_direct_lines,
                "paths": [{"pattern": "server/**", "agent": "backend-ts-dev"}],
            }
        },
    )
    _install_agents(tmp_path, "general-purpose", "backend-python-dev", "tester")
    paths = {
        "server/app.ts": "paths",
        "tests/test_x.py": "test_patterns",
        "src/app.py": "extensions",
        "src/app.ts": "default",
        "src/App.tsx": "not_installed",
    }

    result = _run_cli(tmp_path, *paths)

    assert result.returncode == 0
    assert result.stderr == ""
    for (path, expected_source), row in zip(paths.items(), result.stdout.splitlines(), strict=True):
        arg, agent, source, _test = row.split(chr(9))
        assert (arg, source) == (path, expected_source)
        payload = {
            "hook_event_name": "PreToolUse",
            "cwd": str(tmp_path),
            "tool_name": "Write",
            "tool_input": {"file_path": path, "content": "value += 1\n" * (max_direct_lines + 1)},
        }
        hook = subprocess.run(
            [sys.executable, str(HOOK)],
            cwd=tmp_path,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        assert hook.stderr == ""
        decision = json.loads(hook.stdout)["hookSpecificOutput"]
        assert decision["permissionDecision"] == "deny"
        reason = decision["permissionDecisionReason"]
        match = re.search(r'Agent\(subagent_type="([^"]+)"', reason)
        assert match is not None and match.group(1) == agent
        assert guard.ROUTING_SOURCE_REASONS[source] in reason


def test_resolve_cli_ignores_guard_disable_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(
        tmp_path,
        {
            "implementation_routing": {
                "paths": [{"pattern": "server/**", "agent": "backend-ts-dev"}]
            }
        },
        {"implementation_routing": {"enabled": False}},
    )

    config_disabled = _run_cli(tmp_path, "server/app.ts")
    monkeypatch.setenv("ORCHEX_IMPL_ROUTING", "off")
    env_disabled = _run_cli(tmp_path, "server/app.ts")

    for result in (config_disabled, env_disabled):
        assert result.returncode == 0
        assert result.stderr == ""
        assert result.stdout == "server/app.ts\tbackend-ts-dev\tpaths\t-\n"


def test_resolve_cli_warns_and_uses_defaults_for_invalid_settings(tmp_path: Path) -> None:
    _configure(tmp_path, {"implementation_routing": "garbage"})

    result = _run_cli(tmp_path, "src/app.py")

    assert result.returncode == 0
    assert result.stdout == "src/app.py\tbackend-python-dev\textensions\t-\n"
    assert result.stderr == (
        "impl-routing-guard: implementation_routing に不正な値があったため、その値を無視しました\n"
    )


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("--project", "missing", "app.py"),
        ("--project", "file.txt", "app.py"),
        ("app.py", "bad\tname.py"),
        ("app.py", "bad\nname.py"),
        ("app.py", "bad\rname.py"),
    ],
    ids=["no-paths", "missing-project", "project-is-file", "tab", "newline", "carriage-return"],
)
def test_resolve_cli_rejects_invalid_usage_without_output(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    (tmp_path / "file.txt").touch()

    result = _run_cli(tmp_path, *args)

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr


def test_resolve_cli_project_argument_overrides_environment_and_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_project = tmp_path / "env-project"
    _configure(env_project, {"implementation_routing": {"extensions": {".py": "tester"}}})
    explicit_project = tmp_path / "explicit-project"
    _configure(explicit_project, {"implementation_routing": {"extensions": {".py": "debugger"}}})
    _configure(tmp_path, {})

    cwd_result = _run_cli(tmp_path, "app.py")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(env_project))
    env_result = _run_cli(tmp_path, "app.py")
    explicit_result = _run_cli(tmp_path, "--project", "explicit-project", "app.py")

    assert cwd_result.returncode == env_result.returncode == explicit_result.returncode == 0
    assert cwd_result.stdout == "app.py\tbackend-python-dev\textensions\t-\n"
    assert env_result.stdout == "app.py\ttester\textensions\t-\n"
    assert explicit_result.stdout == "app.py\tdebugger\textensions\t-\n"


def test_resolve_cli_installed_agents_requires_agents_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(REPO_ROOT / "packages/core/hooks"))
    route_config = load_module(
        "resolve_cli_route_config", "packages/agent-routing/hooks/route_config.py"
    )
    assert route_config.installed_agents("") is None
    assert route_config.installed_agents(tmp_path) is None
    agents_dir = tmp_path / ".claude/agents"
    agents_dir.parent.mkdir()
    agents_dir.touch()
    assert route_config.installed_agents(tmp_path) is None

    agents_dir.unlink()
    agents_dir.mkdir()
    (agents_dir / "directory.md").mkdir()
    (agents_dir / "other.txt").touch()
    (agents_dir / "general-purpose.md").touch()
    (agents_dir / "backend-ts-dev.md").touch()
    assert route_config.installed_agents(str(tmp_path)) == {"general-purpose", "backend-ts-dev"}


@pytest.mark.parametrize(
    "args",
    [("app.py", "bad\x1b[31m.py"), ("--project", "bad\x1b[31m", "app.py")],
    ids=["path", "project"],
)
def test_resolve_cli_rejects_escape_character_without_output(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    result = _run_cli(tmp_path, *args)

    assert result.returncode == 2
    assert result.stdout == ""
    assert "パスに制御文字（タブ・改行など）は使えません" in result.stderr


def test_resolve_cli_accepts_spaces_in_paths(tmp_path: Path) -> None:
    _configure(tmp_path / "project dir", {})

    result = _run_cli(tmp_path, "--project", "project dir", "src/app server.py")

    assert result.returncode == 0
    assert result.stdout == "src/app server.py\tbackend-python-dev\textensions\t-\n"
    assert result.stderr == ""


@pytest.mark.parametrize(
    "code_point", [0x3000, 0x00A0], ids=["ideographic-space", "no-break-space"]
)
def test_resolve_cli_accepts_unicode_spaces_in_paths(tmp_path: Path, code_point: int) -> None:
    space = chr(code_point)
    project = f"project{space}dir"
    path = f"src/app{space}server.py"
    _configure(tmp_path / project, {})

    result = _run_cli(tmp_path, "--project", project, path)

    assert result.returncode == 0
    assert result.stdout == f"{path}\tbackend-python-dev\textensions\t-\n"
    assert result.stderr == ""


@pytest.mark.parametrize("code_point", [0x202E, 0x2028], ids=["rtl-override", "line-separator"])
def test_resolve_cli_rejects_forbidden_unicode_without_output(
    tmp_path: Path, code_point: int
) -> None:
    result = _run_cli(tmp_path, "app.py", f"bad{chr(code_point)}name.py")

    assert result.returncode == 2
    assert result.stdout == ""
    assert "パスに制御文字（タブ・改行など）は使えません" in result.stderr
