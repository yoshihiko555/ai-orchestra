"""E2E テスト: ライフサイクル横断シナリオ。

テスト計画 e2e-test-plan.md セクション 9 に対応。
新規導入 → 運用 → パッケージ追加/削除の一気通貫テスト。
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.conftest import requires_writable_repo, run_orchex, run_session_start


class TestLifecycleNewProject:
    """9.1 新規プロジェクト導入 → 運用 → パッケージ追加"""

    def test_setup_session_start_add_package(self, e2e_project: Path) -> None:
        """#68: setup → SessionStart → facet build → パッケージ追加 → SessionStart"""
        result = run_orchex("setup", "essential", project=e2e_project)
        assert result.returncode == 0

        orch = json.loads((e2e_project / ".claude" / "orchestra.json").read_text(encoding="utf-8"))
        assert "core" in orch["installed_packages"]
        assert "agent-routing" in orch["installed_packages"]
        assert "quality-gates" in orch["installed_packages"]

        result = run_session_start(e2e_project, "s1")
        assert result.returncode == 0
        assert "facets built" in result.stdout

        skills_dir = e2e_project / ".claude" / "skills"
        assert (skills_dir / "review" / "SKILL.md").is_file()

        result = run_orchex("install", "codex-suggestions", project=e2e_project)
        assert result.returncode == 0

        result = run_session_start(e2e_project, "s2")
        assert result.returncode == 0
        assert (skills_dir / "codex-system" / "SKILL.md").is_file()

    def test_consecutive_session_start_skips(self, e2e_project: Path) -> None:
        """#69: 連続 SessionStart でスキップ"""
        run_orchex("setup", "essential", project=e2e_project)
        run_session_start(e2e_project, "s1")

        result = run_session_start(e2e_project, "s2")
        assert result.stdout.strip() == ""

        result = run_session_start(e2e_project, "s3")
        assert result.stdout.strip() == ""


class TestLifecycleOrchestraUpdate:
    """9.2 orchestra 側の更新 → プロジェクト反映"""

    @requires_writable_repo
    def test_policy_change_propagation(self, e2e_project: Path, orchestra_dir: Path) -> None:
        """#70: facet policy 変更 → SessionStart → 全参照 skill に伝播"""
        run_orchex("setup", "essential", project=e2e_project)
        run_session_start(e2e_project, "s1")
        run_session_start(e2e_project, "s2")

        policy_path = orchestra_dir / "facets" / "policies" / "code-quality.md"
        original = policy_path.read_text(encoding="utf-8")
        try:
            policy_path.write_text(original + "\n<!-- E2E_POLICY_TEST -->\n", encoding="utf-8")

            result = run_session_start(e2e_project, "s3")
            assert "facets built" in result.stdout

            principles = (e2e_project / ".claude" / "rules" / "coding-principles.md").read_text(
                encoding="utf-8"
            )
            assert "E2E_POLICY_TEST" in principles
        finally:
            policy_path.write_text(original, encoding="utf-8")


class TestLifecycleUninstall:
    """9.3 パッケージ削除 → クリーンアップ"""

    def test_uninstall_removes_facet_artifacts(self, e2e_project: Path) -> None:
        """#73: uninstall → SessionStart → facet 生成物が削除される"""
        run_orchex("setup", "essential", project=e2e_project)
        run_orchex("install", "codex-suggestions", project=e2e_project)
        run_session_start(e2e_project, "s1")

        assert (e2e_project / ".claude" / "skills" / "codex-system" / "SKILL.md").is_file()

        run_orchex("uninstall", "codex-suggestions", project=e2e_project)
        run_session_start(e2e_project, "s2")

        assert not (e2e_project / ".claude" / "skills" / "codex-system" / "SKILL.md").exists()
        assert not (e2e_project / ".claude" / "rules" / "codex-delegation.md").exists()

    def test_uninstall_preserves_other_packages(self, e2e_project: Path) -> None:
        """#74: uninstall 後に残パッケージが正常動作"""
        run_orchex("setup", "essential", project=e2e_project)
        run_orchex("install", "codex-suggestions", project=e2e_project)
        run_session_start(e2e_project, "s1")

        run_orchex("uninstall", "codex-suggestions", project=e2e_project)
        run_session_start(e2e_project, "s2")

        assert (e2e_project / ".claude" / "skills" / "review" / "SKILL.md").is_file()

        settings = json.loads(
            (e2e_project / ".claude" / "settings.local.json").read_text(encoding="utf-8")
        )
        assert "agent-router" in json.dumps(settings.get("hooks", {}))
