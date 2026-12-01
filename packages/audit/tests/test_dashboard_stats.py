"""dashboard_stats.py のユニットテスト。"""

from __future__ import annotations

import pytest

from tests.module_loader import load_module

# dashboard_stats は scripts/ にあり event_logger に依存しないため直接ロード
dashboard_stats = load_module("dashboard_stats", "packages/audit/scripts/dashboard_stats.py")

calc_session_stats = dashboard_stats.calc_session_stats
calc_route_stats = dashboard_stats.calc_route_stats
calc_cli_stats = dashboard_stats.calc_cli_stats
calc_subagent_stats = dashboard_stats.calc_subagent_stats
calc_quality_stats = dashboard_stats.calc_quality_stats
calc_event_distribution = dashboard_stats.calc_event_distribution


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture()
def sample_events() -> list[dict]:
    """テスト用イベント群を返す。"""
    return [
        {"type": "session_start", "sid": "s1", "data": {}},
        {"type": "session_start", "sid": "s2", "data": {}},
        {"type": "session_end", "sid": "s1", "data": {}},
        {
            "type": "route_decision",
            "data": {"expected": "codex", "actual": "codex", "matched": True},
        },
        {
            "type": "route_decision",
            "data": {"expected": "codex", "actual": "archived-one", "matched": False},
        },
        {
            "type": "route_decision",
            "data": {"expected": "archived-one", "actual": "archived-one", "matched": True},
        },
        {
            "type": "cli_call",
            "data": {"tool": "codex", "success": True},
        },
        {
            "type": "cli_call",
            "data": {"tool": "codex", "success": False, "error_type": "timeout"},
        },
        {
            "type": "cli_call",
            "data": {"tool": "archived-one", "success": True},
        },
        {
            "type": "cli_call",
            "data": {"tool": "archived-two", "success": True},
        },
        {
            "type": "subagent_start",
            "data": {"agent_type": "Explore"},
        },
        {
            "type": "subagent_start",
            "data": {"agent_type": "Explore"},
        },
        {
            "type": "subagent_start",
            "data": {"agent_type": "backend-python-dev"},
        },
        {"type": "subagent_end", "data": {"agent_type": "Explore"}},
        {"type": "subagent_end", "data": {"agent_type": "Explore"}},
        {
            "type": "quality_gate",
            "data": {"passed": True},
        },
        {
            "type": "quality_gate",
            "data": {"passed": True},
        },
        {
            "type": "quality_gate",
            "data": {"passed": False},
        },
    ]


# ---------------------------------------------------------------------------
# TestCalcSessionStats
# ---------------------------------------------------------------------------
class TestCalcSessionStats:
    """calc_session_stats のテスト。"""

    def test_empty_events(self) -> None:
        result = calc_session_stats([])
        assert result["total_sessions"] == 0
        assert result["session_starts"] == 0
        assert result["session_ends"] == 0

    def test_counts_sessions(self, sample_events: list[dict]) -> None:
        result = calc_session_stats(sample_events)
        assert result["session_starts"] == 2
        assert result["session_ends"] == 1


# ---------------------------------------------------------------------------
# TestCalcRouteStats
# ---------------------------------------------------------------------------
class TestCalcRouteStats:
    """calc_route_stats のテスト。"""

    def test_empty_events(self) -> None:
        result = calc_route_stats([])
        assert result["total"] == 0
        assert result["match_rate"] == 0.0

    def test_accuracy(self, sample_events: list[dict]) -> None:
        result = calc_route_stats(sample_events)
        assert result["total"] == 3
        assert result["matched"] == 2
        assert result["mismatched"] == 1
        assert abs(result["match_rate"] - 66.7) < 0.1


# ---------------------------------------------------------------------------
# TestCalcCliStats
# ---------------------------------------------------------------------------
class TestCalcCliStats:
    """calc_cli_stats のテスト。"""

    def test_empty_events(self) -> None:
        result = calc_cli_stats([])
        assert result["total"] == 0
        assert result["success_rate"] == 0.0

    def test_counts_tools(self, sample_events: list[dict]) -> None:
        result = calc_cli_stats(sample_events)
        assert result["total"] == 4
        assert result["codex"] == 2
        assert result["by_tool"]["archived-one"] == 1
        assert result["by_tool"]["archived-two"] == 1
        assert result["success"] == 3
        assert "by_tool" in result


# ---------------------------------------------------------------------------
# TestCalcSubagentStats
# ---------------------------------------------------------------------------
class TestCalcCliStatsAgy:
    """EV-43: agy を codex と並べて CLI 別に集計する。"""

    def test_counts_agy_alongside_codex(self) -> None:
        events = [
            {"type": "cli_call", "data": {"tool": "codex", "success": True}},
            {"type": "cli_call", "data": {"tool": "antigravity", "success": True}},
            {
                "type": "cli_call",
                "data": {"tool": "antigravity", "success": False, "error_type": "auth"},
            },
        ]
        result = calc_cli_stats(events)
        assert result["codex"] == 1
        assert result["antigravity"] == 2
        assert result["by_tool"] == {"codex": 1, "antigravity": 2}
        assert "gemini" not in result

    def test_no_agy_calls_does_not_raise(self) -> None:
        result = calc_cli_stats([{"type": "cli_call", "data": {"tool": "codex", "success": True}}])
        assert result["antigravity"] == 0


class TestCalcSubagentStats:
    """calc_subagent_stats のテスト。"""

    def test_empty_events(self) -> None:
        result = calc_subagent_stats([])
        assert result["total_starts"] == 0

    def test_counts_by_type(self, sample_events: list[dict]) -> None:
        result = calc_subagent_stats(sample_events)
        assert result["total_starts"] == 3
        assert result["total_ends"] == 2
        assert result["by_agent_type"]["Explore"] == 2
        assert result["by_agent_type"]["backend-python-dev"] == 1


# ---------------------------------------------------------------------------
# TestCalcQualityStats
# ---------------------------------------------------------------------------
class TestCalcQualityStats:
    """calc_quality_stats のテスト。"""

    def test_empty_events(self) -> None:
        result = calc_quality_stats([])
        assert result["total"] == 0
        assert result["passed"] == 0
        assert result["failed"] == 0

    def test_counts_pass_fail(self, sample_events: list[dict]) -> None:
        result = calc_quality_stats(sample_events)
        assert result["total"] == 3
        assert result["passed"] == 2
        assert result["failed"] == 1


# ---------------------------------------------------------------------------
# TestCalcEventDistribution
# ---------------------------------------------------------------------------
class TestCalcEventDistribution:
    """calc_event_distribution のテスト。"""

    def test_empty_events(self) -> None:
        result = calc_event_distribution([])
        assert result == {}

    def test_distribution(self, sample_events: list[dict]) -> None:
        result = calc_event_distribution(sample_events)
        assert result["session_start"] == 2
        assert result["route_decision"] == 3
        assert result["cli_call"] == 4
        assert result["quality_gate"] == 3

    def test_none_and_empty_type_mapped_to_unknown(self) -> None:
        events = [
            {"type": None, "data": {}},
            {"type": "", "data": {}},
            {"data": {}},
        ]
        result = calc_event_distribution(events)
        assert result["unknown"] == 3


class TestRoutingSuggestionEvents:
    """routing_suggestion を含むログでも既存の集計値が変わらない（audit EV-30）。"""

    def test_routing_suggestion_does_not_change_existing_stats(
        self, sample_events: list[dict]
    ) -> None:
        routing = {
            "type": "routing_suggestion",
            "sid": "s1",
            "data": {"engine": "jev", "status": "ok", "suggested": "tester", "p_none": 0.2},
        }
        with_routing = [*sample_events, routing]

        for calc in (
            calc_session_stats,
            calc_route_stats,
            calc_cli_stats,
            calc_subagent_stats,
            calc_quality_stats,
        ):
            assert calc(with_routing) == calc(sample_events)
        distribution = calc_event_distribution(with_routing)
        assert distribution.pop("routing_suggestion") == 1
        assert distribution == calc_event_distribution(sample_events)


class TestAgyInTextReports:
    """EV-43: dashboard / analyze-cli-usage のテキスト出力が agy を CLI 別に出す。"""

    def test_dashboard_text_shows_agy(self) -> None:
        dashboard = load_module("dashboard", "packages/audit/scripts/dashboard.py")
        events = [
            {"type": "cli_call", "data": {"tool": "codex", "success": True}},
            {"type": "cli_call", "data": {"tool": "antigravity", "success": True}},
        ]
        text = dashboard.render_dashboard(events)
        assert "codex: 1" in text
        assert "antigravity: 1" in text

    def test_dashboard_text_without_agy_does_not_raise(self) -> None:
        dashboard = load_module("dashboard", "packages/audit/scripts/dashboard.py")
        text = dashboard.render_dashboard([{"type": "cli_call", "data": {"tool": "codex"}}])
        assert "antigravity: 0" in text

    def test_analyze_cli_usage_counts_agy_by_tool(self) -> None:
        analyze = load_module("analyze_cli_usage", "packages/audit/scripts/analyze-cli-usage.py")
        calls = [
            {"data": {"tool": "codex", "success": True, "prompt": "a"}},
            {"data": {"tool": "antigravity", "success": True, "prompt": "b"}},
        ]
        result = analyze.analyze(calls)
        assert result["by_tool"] == {"codex": 1, "antigravity": 1}
        assert "antigravity: 1" in analyze.render_text(result, "all")

    def test_analyze_cli_usage_without_agy_does_not_raise(self) -> None:
        analyze = load_module("analyze_cli_usage", "packages/audit/scripts/analyze-cli-usage.py")
        result = analyze.analyze([{"data": {"tool": "codex", "success": True}}])
        assert "antigravity" not in result["by_tool"]
        analyze.render_text(result, "all")
