import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.module_loader import REPO_ROOT, load_module

hook_common = load_module("hook_common", "packages/core/hooks/hook_common.py")


@pytest.mark.parametrize("tool", ["codex", "antigravity", "auto"])
def test_configured_agent_tool_preserves_raw_tool(tool: str) -> None:
    config = {"agents": {"researcher": {"tool": tool}}, "codex": {"enabled": False}}
    assert hook_common.configured_agent_tool("researcher", config) == tool


@pytest.mark.parametrize(
    "config",
    [None, {}, {"agents": None}, {"agents": "invalid"}, {"agents": {"researcher": "invalid"}}],
)
def test_configured_agent_tool_defaults_to_direct(config: object) -> None:
    assert hook_common.configured_agent_tool("researcher", config) == "claude-direct"


def test_antigravity_without_cli_section_defaults_to_enabled() -> None:
    config = {"agents": {"researcher": {"tool": "antigravity"}}}

    routing = hook_common.resolve_agent_routing("researcher", config)

    assert hook_common.get_agent_tool("researcher", config) == "antigravity"
    assert routing["tool"] == "antigravity"
    assert routing["antigravity"]["model"] == ""
    assert routing["antigravity"]["flags"] == ""
    assert routing["notes"] == []


@pytest.mark.parametrize("cli", ["codex", "antigravity"])
@pytest.mark.parametrize("use_auto", [False, True], ids=["explicit", "auto"])
@pytest.mark.parametrize("model", ["-custom-model", "_custom-model", "é-model"])
def test_model_without_ascii_alphanumeric_start_excludes_cli(
    cli: str, use_auto: bool, model: str
) -> None:
    config = {
        "agents": {"researcher": {"tool": "auto" if use_auto else cli}},
        cli: {"model": model},
    }

    routing = hook_common.resolve_agent_routing("researcher", config)

    assert routing["tool"] == ("auto" if use_auto else "claude-direct")
    assert cli not in routing
    assert routing["notes"] == [f"{cli}.model must start with a letter or digit -> {cli} disabled"]
    if use_auto:
        other_cli = "antigravity" if cli == "codex" else "codex"
        assert other_cli in routing


@pytest.mark.parametrize(
    ("cli", "model", "expected_model"),
    [
        ("codex", "", hook_common.DEFAULT_CODEX_MODEL),
        ("antigravity", "", ""),
        ("codex", "1-model", "1-model"),
        ("antigravity", "1-model", "1-model"),
    ],
)
def test_model_with_default_or_digit_start_keeps_cli(
    cli: str, model: str, expected_model: str
) -> None:
    config = {"agents": {"researcher": {"tool": cli}}, cli: {"model": model}}

    routing = hook_common.resolve_agent_routing("researcher", config)

    assert routing["tool"] == cli
    assert routing[cli]["model"] == expected_model
    assert routing["notes"] == []


def test_invalid_antigravity_allowlist_is_injected_as_routing_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    config_dir = tmp_path / ".claude" / "config" / "agent-routing"
    config_dir.mkdir(parents=True)
    (config_dir / "cli-tools.yaml").write_text(
        "agents:\n  researcher:\n    tool: antigravity\n"
        "antigravity:\n  model: gemini-4-neon-high\n  model_allowlist: [gemini-4-neon-high]\n",
        encoding="utf-8",
    )
    (config_dir / "cli-tools.local.yaml").write_text(
        "antigravity:\n  model_allowlist: [1]\n", encoding="utf-8"
    )
    hook = REPO_ROOT / "packages" / "core" / "hooks" / "inject-shared-context.py"

    output = subprocess.run(
        [sys.executable, str(hook)],
        input=json.dumps({"hook_event_name": "SubagentStart", "agent_type": "researcher"}),
        capture_output=True,
        text=True,
        check=True,
        timeout=5,
    )

    context = json.loads(output.stdout)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith("[Resolved Routing]\n")
    assert "- tool: antigravity" in context.splitlines()
    assert "- antigravity.model: gemini-4-neon-high" in context.splitlines()
    assert "- note: antigravity.model_allowlist must be a list of strings" in context.splitlines()
    assert "- WARN:" not in context


def test_read_hook_input_valid_json(monkeypatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"tool_name":"Edit"}'))
    assert hook_common.read_hook_input() == {"tool_name": "Edit"}


def test_read_hook_input_invalid_json(monkeypatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("{invalid-json"))
    assert hook_common.read_hook_input() == {}


def test_read_hook_input_returns_empty_dict_for_top_level_list(monkeypatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps([1, 2])))
    assert hook_common.read_hook_input() == {}


def test_read_hook_input_returns_empty_dict_for_top_level_string(monkeypatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps("just a string")))
    assert hook_common.read_hook_input() == {}


def test_get_field_returns_value_or_empty_string() -> None:
    data = {"name": "alice", "empty": "", "none": None, "zero": 0}
    assert hook_common.get_field(data, "name") == "alice"
    assert hook_common.get_field(data, "missing") == ""
    assert hook_common.get_field(data, "empty") == ""
    assert hook_common.get_field(data, "none") == ""
    assert hook_common.get_field(data, "zero") == ""


def test_get_field_coerces_non_string_value_to_string() -> None:
    assert hook_common.get_field({"x": 5}, "x") == "5"
    assert hook_common.get_field({}, "x") == ""


class TestIsAsyncLaunch:
    def test_async_returns_true_when_is_async_is_true(self) -> None:
        assert hook_common.is_async_launch({"isAsync": True}) is True

    def test_async_returns_true_when_status_is_async_launched(self) -> None:
        assert hook_common.is_async_launch({"status": "async_launched"}) is True

    def test_async_returns_false_for_normal_dict(self) -> None:
        assert hook_common.is_async_launch({"status": "completed"}) is False

    def test_async_returns_false_for_plain_string(self) -> None:
        assert hook_common.is_async_launch("done") is False

    def test_async_returns_false_for_none(self) -> None:
        assert hook_common.is_async_launch(None) is False


class TestIsTaskNotification:
    def test_notification_returns_true_when_prompt_starts_with_tag(self) -> None:
        prompt = "<task-notification>\n<task-id>abc</task-id>\n</task-notification>"
        assert hook_common.is_task_notification(prompt) is True

    def test_notification_returns_true_with_leading_whitespace(self) -> None:
        assert hook_common.is_task_notification("  \n<task-notification>...") is True

    def test_notification_returns_false_for_normal_prompt(self) -> None:
        assert hook_common.is_task_notification("テストを書いて") is False

    def test_notification_returns_false_when_tag_appears_mid_body(self) -> None:
        prompt = "この文章の <task-notification> タグを説明して"
        assert hook_common.is_task_notification(prompt) is False


class TestIsHarnessPrompt:
    @pytest.mark.parametrize(
        "prompt",
        [
            "<task-notification>\n<task-id>abc</task-id>\n</task-notification>",
            '<agent-message from="a266234be5dae5c0e">\n[Subagent hand-back] 次の plan を立てて',
            "  \n<agent-message>\n本文",
            '<agent-message\tfrom="x">',
        ],
    )
    def test_returns_true_for_notification_and_agent_message(self, prompt: str) -> None:
        assert hook_common.is_harness_prompt(prompt) is True

    @pytest.mark.parametrize(
        "prompt",
        [
            "テストを書いて",
            "この <agent-message> タグの意味を説明して",
            "<agent-messages>は独自タグです",
            "",
        ],
    )
    def test_returns_false_for_user_input(self, prompt: str) -> None:
        assert hook_common.is_harness_prompt(prompt) is False


class TestIsTestPath:
    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("tests/test_auth.py", True),
            ("src/foo_test.py", True),
            ("frontend/button.test.tsx", True),
            ("frontend/__tests__/button.ts", True),
            ("src/main.py", False),
            ("", False),
        ],
    )
    def test_any_scope_matches_existing_detector_behavior(self, path: str, expected: bool) -> None:
        assert hook_common.is_test_path(path, scope="any") is expected

    def test_any_scope_can_skip_javascript_patterns(self) -> None:
        assert hook_common.is_test_path("frontend/button.test.tsx", scope="any")
        assert not hook_common.is_test_path(
            "frontend/button.test.tsx", scope="any", include_js=False
        )

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("packages/quality-gates/tests/fixture.txt", True),
            ("packages/core/tests/helpers/data.json", True),
            ("packages\\core\\tests\\helpers\\data.json", True),
            ("tests/unit/test_hook_common.py", True),
            ("tests/unit/hook_common_test.py", True),
            ("tests/unit/helper.py", False),
            ("tests/unit/button.test.tsx", False),
            ("src/__tests__/button.ts", False),
        ],
    )
    def test_scoped_scope_matches_evaluation_set_behavior(self, path: str, expected: bool) -> None:
        assert hook_common.is_test_path(path, scope="scoped") is expected

    def test_unknown_scope_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Unknown scope"):
            hook_common.is_test_path("tests/test_auth.py", scope="unknown")


# =========================================================================
# load_package_config
# =========================================================================


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


class TestWriteJson:
    def test_write_json_does_not_leave_tmp_file(self, tmp_path: Path) -> None:
        path = tmp_path / "data.json"

        hook_common.write_json(str(path), {"key": "value"})

        leftover_tmp_files = list(path.parent.glob(f"{path.name}.tmp.*"))
        assert leftover_tmp_files == []

    def test_write_json_overwrites_existing_file(self, tmp_path: Path) -> None:
        path = tmp_path / "data.json"

        hook_common.write_json(str(path), {"key": "first"})
        hook_common.write_json(str(path), {"key": "second"})

        assert json.loads(path.read_text(encoding="utf-8")) == {"key": "second"}

    def test_write_json_reraises_and_removes_tmp_file_on_replace_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "data.json"

        def _raise_os_error(_src: str, _dst: str) -> None:
            raise OSError("simulated replace failure")

        monkeypatch.setattr(os, "replace", _raise_os_error)

        with pytest.raises(OSError):
            hook_common.write_json(str(path), {"key": "value"})

        leftover_tmp_files = list(path.parent.glob(f"{path.name}.tmp.*"))
        assert leftover_tmp_files == []

    def test_write_json_preserves_existing_file_permissions(self, tmp_path: Path) -> None:
        path = tmp_path / "data.json"
        path.write_text(json.dumps({"key": "first"}), encoding="utf-8")
        os.chmod(str(path), 0o600)

        hook_common.write_json(str(path), {"key": "second"})

        assert os.stat(str(path)).st_mode & 0o777 == 0o600


class TestLoadPackageConfig:
    def test_project_local_overrides_orchestra_base(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """base が orchestra dir にあっても project dir の .local が優先される。"""
        orchestra_dir = tmp_path / "orchestra"
        project_dir = tmp_path / "project"

        # orchestra dir にベース設定を配置
        base_path = orchestra_dir / "packages" / "mypkg" / "config" / "settings.json"
        _write_json(base_path, {"key": "base", "only_base": True})

        # project dir にローカル上書きを配置
        local_path = project_dir / ".claude" / "config" / "mypkg" / "settings.local.json"
        _write_json(local_path, {"key": "local"})

        monkeypatch.setenv("AI_ORCHESTRA_DIR", str(orchestra_dir))

        result = hook_common.load_package_config("mypkg", "settings.json", str(project_dir))
        assert result["key"] == "local"  # local override が効いている
        assert result["only_base"] is True  # base のキーは保持


# =========================================================================
# has_project_config
#
# project 自身が package config を明示導入しているか（base または .local）を
# 判定するヘルパー。パッケージ同梱フォールバックを opt-in と誤認しないための
# ガードとして codex-suggestions が利用する（Issue #129 PR #247 レビュー指摘）。
# =========================================================================


class TestHasProjectConfig:
    def test_true_when_base_config_exists(self, tmp_path: Path) -> None:
        config_dir = tmp_path / "project" / ".claude" / "config" / "mypkg"
        _write_json(config_dir / "settings.json", {"key": "base"})

        assert hook_common.has_project_config("mypkg", "settings.json", str(tmp_path / "project"))

    def test_true_when_only_local_override_exists(self, tmp_path: Path) -> None:
        config_dir = tmp_path / "project" / ".claude" / "config" / "mypkg"
        _write_json(config_dir / "settings.local.json", {"key": "local"})

        assert hook_common.has_project_config("mypkg", "settings.json", str(tmp_path / "project"))

    def test_false_when_only_bundled_fallback_exists(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """project-local な config が無く $AI_ORCHESTRA_DIR 同梱の config のみ
        存在する場合は False（package fallback は project の opt-in ではない）。"""
        orchestra_dir = tmp_path / "orchestra"
        project_dir = tmp_path / "project"
        _write_json(
            orchestra_dir / "packages" / "mypkg" / "config" / "settings.json", {"key": "base"}
        )
        (project_dir / ".claude").mkdir(parents=True)
        monkeypatch.setenv("AI_ORCHESTRA_DIR", str(orchestra_dir))

        assert not hook_common.has_project_config("mypkg", "settings.json", str(project_dir))

    def test_false_when_neither_exists(self, tmp_path: Path) -> None:
        assert not hook_common.has_project_config(
            "mypkg", "settings.json", str(tmp_path / "project")
        )

    def test_false_when_project_dir_empty(self) -> None:
        """project_dir が空文字の場合はカレントディレクトリを誤検出せず無条件で False。"""
        assert not hook_common.has_project_config("mypkg", "settings.json", "")


# =========================================================================
# is_cli_enabled
#
# 元々 agent-routing パッケージ所有だったが、codex-suggestions /
# image-generation が agent-routing に依存せず利用できるよう core に
# 引き上げた（route_config.is_cli_enabled はここからの re-export）。
# =========================================================================


class TestIsCliEnabled:
    def test_enabled_true(self) -> None:
        assert hook_common.is_cli_enabled("codex", {"codex": {"enabled": True}}) is True

    def test_enabled_false(self) -> None:
        assert hook_common.is_cli_enabled("codex", {"codex": {"enabled": False}}) is False

    def test_missing_section_defaults_to_true(self) -> None:
        """CLI セクション自体が config に存在しない場合は後方互換で True。"""
        assert hook_common.is_cli_enabled("codex", {}) is True

    def test_non_dict_section_defaults_to_true(self) -> None:
        """セクションが dict でない壊れた config でも True にフォールバック。"""
        assert hook_common.is_cli_enabled("codex", {"codex": "not-a-dict"}) is True

    # --- default 引数（Issue #129, EV-15: codex-suggestions 向けの呼び出し元限定デフォルト）---

    def test_missing_section_honors_explicit_default_false(self) -> None:
        """セクション未定義時、呼び出し元が default=False を渡せば False になる。

        codex-suggestions は 2026-07-03 人間レビュー裁定によりこの呼び出し方を採用する。
        他の呼び出し元（agent-routing 等）は default を渡さず True のまま。
        """
        assert hook_common.is_cli_enabled("codex", {}, default=False) is False

    def test_non_dict_section_honors_explicit_default_false(self) -> None:
        """セクションが dict でない壊れた config でも default=False を尊重する。"""
        assert hook_common.is_cli_enabled("codex", {"codex": "not-a-dict"}, default=False) is False

    def test_explicit_enabled_true_overrides_default_false(self) -> None:
        """enabled: true が明示されていれば default=False でも True になる。"""
        assert (
            hook_common.is_cli_enabled("codex", {"codex": {"enabled": True}}, default=False) is True
        )

    def test_explicit_enabled_false_overrides_default_true(self) -> None:
        """enabled: false が明示されていれば default（省略時 True）に関わらず False になる。"""
        assert hook_common.is_cli_enabled("codex", {"codex": {"enabled": False}}) is False


# =========================================================================
# resolve_root_worktree / resolve_log_root (EV-26)
# =========================================================================


def _require_git() -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not available on PATH")


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=5,
        check=True,
    )


class TestResolveRootWorktree:
    def test_empty_project_dir_returns_none(self) -> None:
        assert hook_common.resolve_root_worktree("") is None

    def test_forwards_explicit_timeout(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # resolve_root_worktree は最大 2 段の subprocess 呼び出しを行う（own
        # worktree 判定 → worktree list フォールバック）。1 段目には常に
        # 呼び出し元が指定した timeout がそのまま渡ることを検証する
        # （2 段目は残り予算で呼ばれるため厳密に同値にはならない）。
        calls: list[dict[str, object]] = []

        def _run(*_args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append(dict(kwargs))
            return subprocess.CompletedProcess([], 1, stdout="", stderr="")

        monkeypatch.setattr(hook_common.subprocess, "run", _run)

        assert hook_common.resolve_root_worktree(str(tmp_path), timeout=0.25) is None
        assert calls
        assert calls[0]["timeout"] == 0.25

    def test_omitted_timeout_uses_existing_default(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[dict[str, object]] = []

        def _run(*_args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append(dict(kwargs))
            return subprocess.CompletedProcess([], 1, stdout="", stderr="")

        monkeypatch.setattr(hook_common.subprocess, "run", _run)

        assert hook_common.resolve_root_worktree(str(tmp_path)) is None
        assert calls
        assert calls[0]["timeout"] == hook_common.GIT_COMMAND_TIMEOUT_SECONDS

    def test_linked_worktree_returns_original_repo_root(self, tmp_path: Path) -> None:
        _require_git()
        root_repo = tmp_path / "root-repo"
        linked_worktree = tmp_path / "linked-worktree"
        root_repo.mkdir()

        _run_git(root_repo, "init")
        _run_git(root_repo, "config", "user.email", "test@example.com")
        _run_git(root_repo, "config", "user.name", "Test User")
        _run_git(root_repo, "config", "commit.gpgsign", "false")
        (root_repo / "tracked.txt").write_text("initial\n", encoding="utf-8")
        _run_git(root_repo, "add", "tracked.txt")
        _run_git(root_repo, "commit", "-m", "initial")
        _run_git(root_repo, "worktree", "add", "-b", "test-linked", str(linked_worktree))

        result = hook_common.resolve_root_worktree(str(linked_worktree))

        assert result is not None
        assert Path(result).resolve() == root_repo.resolve()
        assert Path(result).resolve() != linked_worktree.resolve()

    def test_ordinary_repo_returns_repo_root(self, tmp_path: Path) -> None:
        _require_git()
        repo = tmp_path / "ordinary-repo"
        repo.mkdir()
        _run_git(repo, "init")

        result = hook_common.resolve_root_worktree(str(repo))

        assert result is not None
        assert Path(result).resolve() == repo.resolve()

    def test_separate_git_dir_resolves_primary_worktree(self, tmp_path: Path) -> None:
        """separate-git-dir の物理配置を root worktree と誤認しない回帰ガード。"""
        _require_git()
        repo = tmp_path / "separate-git-dir-repo"
        external_git_dir = tmp_path / "external.git"
        repo.mkdir()
        _run_git(repo, "init", f"--separate-git-dir={external_git_dir}")

        result = hook_common.resolve_root_worktree(str(repo))

        assert result is not None
        assert Path(result).resolve() == repo.resolve()

    def test_separate_git_dir_repo_own_linked_worktree_fails_safe_to_none(
        self, tmp_path: Path
    ) -> None:
        """separate-git-dir な main worktree を持つ linked worktree からの解決は

        安全に None へフォールバックする（誤ったパスを返さない）。

        Git 自身が main worktree の実体パスをどこにも保持していないため、
        ``git worktree list --porcelain`` の先頭エントリは main worktree の
        git dir 自身（common dir）を worktree として報告する。この関数は
        先頭エントリが common dir と一致するケースを検出して None を返し、
        誤った（かつ resolve_log_root の .claude チェックをすり抜けうる）
        root を返さないようにする。これは Git 自体の制約に対する既知の
        残存ギャップであり、完全な解決は本関数の範囲外（Git がこの情報を
        提供しない限り原理的に不可能）。
        """
        _require_git()
        repo = tmp_path / "separate-git-dir-repo"
        external_git_dir = tmp_path / "external.git"
        linked_worktree = tmp_path / "linked-of-separate-repo"
        repo.mkdir()
        _run_git(repo, "init", f"--separate-git-dir={external_git_dir}")
        _run_git(repo, "config", "user.email", "test@example.com")
        _run_git(repo, "config", "user.name", "Test User")
        _run_git(repo, "config", "commit.gpgsign", "false")
        (repo / "tracked.txt").write_text("initial\n", encoding="utf-8")
        _run_git(repo, "add", "tracked.txt")
        _run_git(repo, "commit", "-m", "initial")
        _run_git(repo, "worktree", "add", "-b", "test-linked", str(linked_worktree))

        result = hook_common.resolve_root_worktree(str(linked_worktree))

        assert result is None

    def test_ambient_git_dir_does_not_override_cwd(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _require_git()
        unrelated_repo = tmp_path / "unrelated-repo"
        cwd_repo = tmp_path / "cwd-repo"
        unrelated_repo.mkdir()
        cwd_repo.mkdir()
        _run_git(unrelated_repo, "init")
        _run_git(cwd_repo, "init")
        monkeypatch.setenv("GIT_DIR", str(unrelated_repo / ".git"))

        result = hook_common.resolve_root_worktree(str(cwd_repo))

        assert result is not None
        assert Path(result).resolve() == cwd_repo.resolve()

    def test_non_git_directory_returns_none(self, tmp_path: Path) -> None:
        _require_git()
        plain_dir = tmp_path / "plain"
        plain_dir.mkdir()

        assert hook_common.resolve_root_worktree(str(plain_dir)) is None

    def test_missing_git_returns_none(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _raise_file_not_found(*_args: object, **_kwargs: object) -> None:
            raise FileNotFoundError

        monkeypatch.setattr(hook_common.subprocess, "run", _raise_file_not_found)

        assert hook_common.resolve_root_worktree(str(tmp_path)) is None

    def test_unicode_decode_error_returns_none(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _raise_unicode_decode_error(*_args: object, **_kwargs: object) -> None:
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid")

        monkeypatch.setattr(hook_common.subprocess, "run", _raise_unicode_decode_error)

        assert hook_common.resolve_root_worktree(str(tmp_path)) is None


class TestResolveLogRoot:
    def test_returns_root_when_root_has_claude_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project_dir = tmp_path / "project"
        root_dir = tmp_path / "root"
        project_dir.mkdir()
        (root_dir / ".claude").mkdir(parents=True)
        monkeypatch.setattr(
            hook_common,
            "resolve_root_worktree",
            lambda _project_dir, **_kwargs: str(root_dir),
        )

        assert hook_common.resolve_log_root(str(project_dir)) == str(root_dir)

    def test_falls_back_when_root_has_no_claude_dir(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project_dir = tmp_path / "project"
        root_dir = tmp_path / "root"
        project_dir.mkdir()
        root_dir.mkdir()
        monkeypatch.setattr(
            hook_common,
            "resolve_root_worktree",
            lambda _project_dir, **_kwargs: str(root_dir),
        )

        assert hook_common.resolve_log_root(str(project_dir)) == str(project_dir)

    def test_falls_back_when_root_cannot_be_resolved(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project_dir = tmp_path / "project"
        project_dir.mkdir()
        monkeypatch.setattr(
            hook_common,
            "resolve_root_worktree",
            lambda _project_dir, **_kwargs: None,
        )

        assert hook_common.resolve_log_root(str(project_dir)) == str(project_dir)

    def test_forwards_timeout_to_root_resolution(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        project_dir = tmp_path / "project"
        root_dir = tmp_path / "root"
        project_dir.mkdir()
        (root_dir / ".claude").mkdir(parents=True)
        received: dict[str, object] = {}

        def _resolve_root(project: str, *, timeout: float) -> str:
            received["project_dir"] = project
            received["timeout"] = timeout
            return str(root_dir)

        monkeypatch.setattr(hook_common, "resolve_root_worktree", _resolve_root)

        assert hook_common.resolve_log_root(str(project_dir), timeout=0.75) == str(root_dir)
        assert received == {"project_dir": str(project_dir), "timeout": 0.75}


# =========================================================================
# resolve_path_within
# =========================================================================


class TestResolvePathWithin:
    def test_normal_relative_path_resolves_under_project_dir(self, tmp_path: Path) -> None:
        """通常の相対パスは project_dir 配下に解決される。"""
        project_dir = tmp_path / "project"
        project_dir.mkdir()

        result = hook_common.resolve_path_within(str(project_dir), "logs/sub", "out.jsonl")

        assert result == str(project_dir / "logs" / "sub" / "out.jsonl")

    def test_relative_path_with_parent_traversal_returns_none(self, tmp_path: Path) -> None:
        """`../` で project_dir の外を指す場合は None を返す。"""
        project_dir = tmp_path / "project"
        project_dir.mkdir()
        (tmp_path / "outside").mkdir()

        result = hook_common.resolve_path_within(
            str(project_dir), "../../../tmp/outside", "out.jsonl"
        )

        assert result is None

    def test_absolute_path_outside_project_dir_returns_none(self, tmp_path: Path) -> None:
        """絶対パスが project_dir の外を指す場合は None を返す。"""
        project_dir = tmp_path / "project"
        project_dir.mkdir()
        outside_dir = tmp_path / "outside"
        outside_dir.mkdir()

        result = hook_common.resolve_path_within(str(project_dir), str(outside_dir), "out.jsonl")

        assert result is None

    def test_symlink_escaping_project_dir_returns_none(self, tmp_path: Path) -> None:
        """project_dir 配下の symlink が外部を指す場合、realpath 解決で検出し None を返す。"""
        project_dir = tmp_path / "project"
        project_dir.mkdir()
        outside_dir = tmp_path / "outside"
        outside_dir.mkdir()

        symlink_path = project_dir / "logs_link"
        symlink_path.symlink_to(outside_dir, target_is_directory=True)

        result = hook_common.resolve_path_within(str(project_dir), "logs_link", "out.jsonl")

        assert result is None
