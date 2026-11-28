"""kpi-report の実装振り分け集計のテスト（audit EV-42）。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.module_loader import REPO_ROOT, load_module

SCRIPT_PATH = "packages/audit/scripts/kpi-report.py"
SESSION_ID = "routing-session"
kpi_report = load_module("kpi_report", SCRIPT_PATH)


def _event(
    event_type: str, second: int, fields: object = None, *, session_id: str = SESSION_ID
) -> dict:
    return {
        "v": 1,
        "type": event_type,
        "sid": session_id,
        "ts": f"2026-11-29T10:00:{second:02d}+00:00",
        "data": fields,
    }


def _deny(second: int, agent: str = "backend-python-dev") -> dict:
    return _event("impl_routing", second, {"decision": "deny", "agent": agent})


def test_counts_decisions_and_denials_by_agent() -> None:
    events = [
        _event("impl_routing", 1, {"decision": "allow", "agent": "backend-python-dev"}),
        _deny(2),
        _deny(3, "tester"),
        _deny(4),
        _event("impl_routing", 5, {"decision": "bash_write"}),
    ]

    assert kpi_report.build_scorecard(events)["implementation_routing"] == {
        "allow": 1,
        "deny": 3,
        "bash_write": 1,
        "deny_by_agent": {"backend-python-dev": 2, "tester": 1},
        "deny_followed_by_agent_start": 0,
    }


@pytest.mark.parametrize(
    ("start_second", "agent_type", "start_session", "expected"),
    [
        (3, "backend-python-dev", SESSION_ID, 1),
        (5, "backend-python-dev", SESSION_ID, 0),
        (3, "tester", SESSION_ID, 0),
        (3, "backend-python-dev", "other-session", 0),
        (2, "backend-python-dev", SESSION_ID, 0),
        (4, "backend-python-dev", SESSION_ID, 0),
    ],
    ids=[
        "same-agent-before-next-input",
        "same-agent-after-next-input",
        "different-agent",
        "different-session",
        "same-time-as-deny",
        "same-time-as-next-input",
    ],
)
def test_counts_only_matching_starts_between_deny_and_next_input(
    start_second: int, agent_type: str, start_session: str, expected: int
) -> None:
    events = [
        _event(
            "subagent_start", start_second, {"agent_type": agent_type}, session_id=start_session
        ),
        _event("routing_suggestion", 4),
        _deny(2),
        _event("routing_suggestion", 3, session_id="other-session"),
    ]

    routing = kpi_report.build_scorecard(events)["implementation_routing"]

    assert routing["deny_followed_by_agent_start"] == expected


@pytest.mark.parametrize(
    ("prompt_fields", "start_second", "expected"),
    [
        ({"input_kind": "human", "user_input_excerpt": "ok"}, 3, 0),
        ({"input_kind": "human", "user_input_excerpt": "ok"}, 2, 0),
        ({"input_kind": "slash", "user_input_excerpt": "/go"}, 3, 0),
        ({"input_kind": "harness", "user_input_excerpt": "<task-notification>完了"}, 3, 1),
        ({"user_input_excerpt": "続けて"}, 3, 0),
        ({"user_input_excerpt": "<task-notification>完了"}, 3, 1),
        ({"user_input_excerpt": '<agent-message from="agent">完了'}, 3, 1),
    ],
    ids=[
        "short-human-input",
        "same-time-as-human-input",
        "slash-command",
        "harness-prompt",
        "legacy-human-input",
        "legacy-task-notification",
        "legacy-agent-message",
    ],
)
def test_prompt_input_kind_controls_deny_window(
    prompt_fields: dict[str, str], start_second: int, expected: int
) -> None:
    events = [
        _deny(1),
        _event("subagent_start", start_second, {"agent_type": "backend-python-dev"}),
        _event("prompt", 2, prompt_fields),
    ]

    routing = kpi_report.build_scorecard(events)["implementation_routing"]

    assert routing["deny_followed_by_agent_start"] == expected


def test_one_start_counts_each_preceding_deny() -> None:
    events = [
        _deny(1),
        _deny(2),
        _event("subagent_start", 3, {"agent_type": "backend-python-dev"}),
    ]

    routing = kpi_report.build_scorecard(events)["implementation_routing"]

    assert routing["deny_followed_by_agent_start"] == 2


def test_repeated_starts_count_the_same_deny_once() -> None:
    events = [
        _deny(1),
        _event("subagent_start", 2, {"agent_type": "backend-python-dev"}),
        _event("subagent_start", 3, {"agent_type": "backend-python-dev"}),
    ]

    routing = kpi_report.build_scorecard(events)["implementation_routing"]

    assert routing["deny_followed_by_agent_start"] == 1


def test_empty_scorecard_includes_zero_implementation_routing_counts() -> None:
    assert kpi_report.build_scorecard([])["implementation_routing"] == {
        "allow": 0,
        "deny": 0,
        "bash_write": 0,
        "deny_by_agent": {},
        "deny_followed_by_agent_start": 0,
    }


def test_malformed_data_still_counts_denials_with_a_valid_decision() -> None:
    events = [
        {"type": "impl_routing"},
        _event("impl_routing", 1, ["deny"]),
        _event("impl_routing", 2, {"decision": ["deny"]}),
        _event("impl_routing", 3, {"decision": "unknown"}),
        _event("impl_routing", 4, {"decision": "deny", "agent": {"name": "tester"}}),
        _event("impl_routing", 5, {"decision": "deny"}),
        _deny(6, "tester"),
        _event("subagent_start", 7, "tester"),
        _event("subagent_start", 8, {"agent_type": ["tester"]}),
    ]

    assert kpi_report.build_scorecard(events)["implementation_routing"] == {
        "allow": 0,
        "deny": 3,
        "bash_write": 0,
        "deny_by_agent": {"tester": 1},
        "deny_followed_by_agent_start": 0,
    }


def test_kpi_report_cli_renders_implementation_routing(tmp_path: Path) -> None:
    sessions_dir = tmp_path / ".claude" / "logs" / "audit" / "sessions"
    sessions_dir.mkdir(parents=True)
    events = [_deny(1, "tester"), _event("subagent_start", 2, {"agent_type": "tester"})]
    (sessions_dir / f"{SESSION_ID}.jsonl").write_text(
        "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8"
    )
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / SCRIPT_PATH), "--project", str(tmp_path)],
        capture_output=True,
        text=True,
        env={**os.environ, "AI_ORCHESTRA_DIR": str(REPO_ROOT)},
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "## Implementation Routing" in result.stdout
    assert "| 許可 | 0 |" in result.stdout
    assert "| 拒否 | 1 |" in result.stdout
    assert "| Bash での書き込み（推定） | 0 |" in result.stdout
    assert "| 拒否の後に担当が起動 | 1 |" in result.stdout
    assert "  - tester: 1" in result.stdout


def test_allow_events_are_not_treated_as_denials() -> None:
    events = [
        {
            "ts": "2026-11-29T00:00:01Z",
            "sid": "s",
            "type": "impl_routing",
            "data": {"decision": "allow", "agent": "backend-python-dev"},
        },
        {
            "ts": "2026-11-29T00:00:02Z",
            "sid": "s",
            "type": "subagent_start",
            "data": {"agent_type": "backend-python-dev"},
        },
    ]
    result = kpi_report.build_scorecard(events)["implementation_routing"]
    assert result["allow"] == 1
    assert result["deny_followed_by_agent_start"] == 0
