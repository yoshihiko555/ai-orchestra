"""実装の振り分けフックの受け入れ条件（EV-45〜EV-51）。"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from pathlib import Path
from time import perf_counter
from types import ModuleType
from typing import Any

import pytest
import yaml

from tests.module_loader import REPO_ROOT, load_module

HOOK = REPO_ROOT / "packages/agent-routing/hooks/impl-routing-guard.py"
SESSION_ID = "impl-routing-test"
STATE_FILE = Path(".claude/state/impl-routing") / (
    hashlib.sha256(SESSION_ID.encode()).hexdigest() + ".json"
)
AUDIT_LOG = Path(f".claude/logs/audit/sessions/{SESSION_ID}.jsonl")
STATE_UNAVAILABLE_WARNING = (
    "impl-routing-guard: 合計の状態を保存できないため、この編集の行数だけで判定しました"
)


@pytest.fixture(autouse=True)
def _hook_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_ORCHESTRA_DIR", str(REPO_ROOT))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.delenv("ORCHEX_IMPL_ROUTING", raising=False)


@pytest.fixture
def guard(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(HOOK.parent))
    return load_module("impl_routing_guard", str(HOOK.relative_to(REPO_ROOT)))


def _invoke(project: Path, stdin: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=stdin,
        cwd=project,
        capture_output=True,
        check=True,
        text=True,
        timeout=10,
    )


def _run(
    project: Path,
    event: str = "PreToolUse",
    *,
    warned_fields: tuple[str, ...] = (),
    state_unavailable: bool = False,
    **payload: Any,
) -> dict:
    result = _invoke(
        project,
        json.dumps(
            {"hook_event_name": event, "cwd": str(project), "session_id": SESSION_ID} | payload
        ),
    )
    warnings = []
    for field in warned_fields:
        setting = field if field == "implementation_routing" else f"implementation_routing.{field}"
        warnings.append(
            f"impl-routing-guard: {setting} に不正な値があったため、その値を無視しました"
        )
    if state_unavailable:
        warnings.append(STATE_UNAVAILABLE_WARNING)
    assert sorted(result.stderr.splitlines()) == sorted(warnings)
    return json.loads(result.stdout) if result.stdout else {}


def _lines(count: int) -> str:
    return "".join(f"value += {number}\n" for number in range(count))


def _edit(project: Path, lines: int, filename: str = "src/app.py", **payload: Any) -> dict:
    return _run(
        project,
        tool_name="Edit",
        tool_input={"file_path": filename, "old_string": "", "new_string": _lines(lines)},
        **payload,
    )


def _denial(output: dict) -> str:
    assert set(output) == {"hookSpecificOutput"}
    decision = output["hookSpecificOutput"]
    assert set(decision) == {"hookEventName", "permissionDecision", "permissionDecisionReason"}
    assert decision["hookEventName"] == "PreToolUse"
    assert decision["permissionDecision"] == "deny"
    return decision["permissionDecisionReason"]


def _configure(project: Path, base: dict, local: dict | None = None) -> None:
    config_dir = project / ".claude/config/agent-routing"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "cli-tools.yaml").write_text(yaml.safe_dump(base), encoding="utf-8")
    if local is not None:
        (config_dir / "cli-tools.local.yaml").write_text(yaml.safe_dump(local), encoding="utf-8")


def _enable_audit(project: Path, *, enabled: bool = True) -> None:
    config = project / ".claude/config/audit/audit-flags.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"features": {"route_audit": {"enabled": enabled}}}))


def _audit_events(project: Path) -> list[dict]:
    log = project / AUDIT_LOG
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def test_large_edit_denial_names_file_agent_and_budget(tmp_path: Path) -> None:
    reason = _denial(_edit(tmp_path, 11))
    assert reason.startswith("[Implementation Routing]")
    assert "src/app.py" in reason
    assert 'Agent(subagent_type="backend-python-dev", prompt="...")' in reason
    assert "合計が 11 行" in reason
    assert "上限の 10 行" in reason
    assert "残り行数は 10 行" in reason
    assert "Bash" in reason
    assert "担当は implementation_routing の拡張子の表で決まりました。" in reason
    assert "委譲の prompt には、対象ファイル・変更の内容・受け入れ条件を書いてください。" in reason
    assert "value +=" not in reason


@pytest.mark.parametrize("notice", ["<task-notification>", '<agent-message from="agent">'])
def test_cumulative_budget_resets_only_on_human_input(tmp_path: Path, notice: str) -> None:
    assert _edit(tmp_path, 6) == {}
    assert _edit(tmp_path, 4) == {}
    assert "残り行数は 0 行" in _denial(_edit(tmp_path, 1))
    assert _run(tmp_path, "UserPromptSubmit", prompt=f"\n {notice}完了") == {}
    assert "合計が 11 行" in _denial(_edit(tmp_path, 1))
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": 10}
    assert _run(tmp_path, "UserPromptSubmit", prompt="続けて") == {}
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": 0}
    assert _edit(tmp_path, 10) == {}


def test_parallel_edits_share_budget(tmp_path: Path) -> None:
    with ThreadPoolExecutor(max_workers=2) as executor:
        edits = [executor.submit(_edit, tmp_path, 6) for _ in range(2)]
    outcomes = [edit.result() for edit in edits]
    assert outcomes.count({}) == 1
    assert "残り行数は 4 行" in _denial(next(output for output in outcomes if output))
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": 6}


def test_subagent_edit_and_prompt_leave_main_budget_and_audit_alone(tmp_path: Path) -> None:
    _enable_audit(tmp_path)
    assert _edit(tmp_path, 10) == {}
    assert _edit(tmp_path, 20, agent_id="subagent") == {}
    assert _run(tmp_path, "UserPromptSubmit", prompt="続けて", agent_id="subagent") == {}
    assert len(_audit_events(tmp_path)) == 1
    assert _denial(_edit(tmp_path, 1))


def test_out_of_scope_paths_leave_state_and_audit_absent(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _enable_audit(project)
    (project / "link.py").symlink_to(tmp_path / "outside.py")
    (project / "loop.py").symlink_to("loop.py")
    for path in ("notes.md", "config.yaml", ".claude/a.py", "../outside.py", "link.py", "loop.py"):
        assert _edit(project, 20, path) == {}
    assert not (project / STATE_FILE).exists()
    assert _audit_events(project) == []


def test_environment_project_takes_precedence_over_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    child = tmp_path / "child"
    child.mkdir()
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    assert "src/app.py" in _denial(_edit(child, 11, str(tmp_path / "src/app.py")))


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [("a\nb\nc", "a\nx\ny\nz", 3), ("a\nb\nc", "a\nx", 2), ("a\nb", "a\nb\n", 0)],
)
def test_changed_lines_counts_larger_side(
    guard: ModuleType, old: str, new: str, expected: int
) -> None:
    assert guard.changed_lines(old, new) == expected


def test_changed_lines_bounds_large_diff_after_trimming_shared_prefix(
    guard: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(guard, "SequenceMatcher", _raise_unexpected_error)
    prefix = "共通\n" * 20_000
    old = prefix + "".join(f"old {number}\n" for number in range(20_000))
    new = prefix + "".join(f"new {number}\n" for number in range(20_000))

    start = perf_counter()
    assert guard.changed_lines(old, new) == 20_000
    assert perf_counter() - start < 1.0


def test_changed_lines_counts_small_diff_between_large_shared_ends(guard: ModuleType) -> None:
    prefix = "先頭\n" * 20_000
    suffix = "末尾\n" * 20_000
    assert guard.changed_lines(prefix + "旧\n" + suffix, prefix + "新\n" + suffix) == 1


@pytest.mark.parametrize("line_count", [1_000, 2_000])
def test_changed_lines_bounds_repeated_line_diff(guard: ModuleType, line_count: int) -> None:
    old, new = "x\n" * line_count, "y\nx\n" * (line_count // 2)
    start = perf_counter()
    assert guard.changed_lines(old, new) > 10
    assert perf_counter() - start < 1.0


def test_changed_lines_bounds_diff_for_functions_with_interspersed_comments(
    guard: ModuleType,
) -> None:
    old = "".join(f"def f{number}():\n    pass\n\n\n" for number in range(500))
    new = "".join(
        line + ("# comment\n" if line_number % 7 == 0 else "")
        for line_number, line in enumerate(old.splitlines(keepends=True), start=1)
    )
    start = perf_counter()
    assert guard.changed_lines(old, new) > 10
    assert perf_counter() - start < 1.0


def test_changed_lines_counts_newlines_without_splitting_oversized_content(
    guard: ModuleType,
) -> None:
    class UnsplitContent(str):
        def splitlines(self, keepends: bool = False) -> list[str]:
            raise AssertionError("文字数の上限を超えた本文は行に分割しない")

    old = UnsplitContent("x\n" * 1_000_000 + "last")
    new = UnsplitContent("new\n")
    start = perf_counter()
    assert guard.changed_lines(old, new) == 1_000_001
    assert perf_counter() - start < 1.0


def test_write_counts_new_file_and_diffs_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "app.py"
    tool_input = {"file_path": str(path), "content": _lines(20)}
    assert _denial(_run(tmp_path, tool_name="Write", tool_input=tool_input))

    path.write_text(_lines(19) + "changed = 1\n")
    assert _run(tmp_path, tool_name="Write", tool_input=tool_input) == {}
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": 1}


@pytest.mark.parametrize("source_kind", ["invalid_utf8", "too_large", "fifo", "directory"])
def test_unreadable_write_counts_all_new_lines(tmp_path: Path, source_kind: str) -> None:
    path = tmp_path / "app.py"
    if source_kind == "invalid_utf8":
        path.write_bytes(b"\xff")
    elif source_kind == "too_large":
        path.write_text(_lines(11) + " " * 1_000_001)
    elif source_kind == "fifo":
        os.mkfifo(path)
    else:
        path.mkdir()
    result = _run(
        tmp_path, tool_name="Write", tool_input={"file_path": "app.py", "content": _lines(11)}
    )
    assert "合計が 11 行" in _denial(result)


def test_multi_edit_sums_changed_lines_across_edits(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("original\n" * 6 + "keep\n")
    all_edits = [
        {"old_string": "original", "new_string": "updated", "replace_all": True},
        {"old_string": "keep", "new_string": _lines(5)},
    ]
    result = _run(
        tmp_path, tool_name="MultiEdit", tool_input={"file_path": "app.py", "edits": all_edits}
    )
    assert "合計が 11 行" in _denial(result)


def test_multi_edit_denies_using_the_total_at_the_limit_crossing(tmp_path: Path) -> None:
    _configure(tmp_path, {"implementation_routing": {"max_direct_lines": 100}})
    edit = {"old_string": "x\n" * 300, "new_string": "y\nx\n" * 150}
    result = _run(
        tmp_path,
        tool_name="MultiEdit",
        tool_input={"file_path": "app.py", "edits": [edit] * 50},
    )
    assert "合計が 150 行" in _denial(result)


@pytest.mark.parametrize(("line_count", "newline"), [(1, "\n"), (3, "\n"), (3, "\r")])
def test_replace_all_counts_each_matching_line_once(
    tmp_path: Path, line_count: int, newline: str
) -> None:
    (tmp_path / "app.py").write_text(("value " * 20 + newline + "keep" + newline) * line_count)
    tool_input = {
        "file_path": "app.py",
        "old_string": "value",
        "new_string": "item",
        "replace_all": True,
    }

    assert _run(tmp_path, tool_name="Edit", tool_input=tool_input) == {}
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": line_count}


def test_replace_all_counts_nonoverlapping_occurrences_or_one_if_unreadable(tmp_path: Path) -> None:
    tool_input = {
        "file_path": "app.py",
        "old_string": "aa",
        "new_string": _lines(6),
        "replace_all": True,
    }
    assert _run(tmp_path, tool_name="Edit", tool_input=tool_input) == {}
    (tmp_path / "app.py").write_text("aaa")
    assert _run(tmp_path, tool_name="Edit", tool_input=tool_input, session_id=None) == {}
    (tmp_path / "app.py").write_text("aaaa")
    assert "合計が 12 行" in _denial(
        _run(tmp_path, tool_name="Edit", tool_input=tool_input, session_id=None)
    )


@pytest.mark.parametrize("newline", ["\n", "\r"])
def test_replace_all_multiplies_changed_lines_for_multiline_old_string(
    tmp_path: Path, newline: str
) -> None:
    (tmp_path / "app.py").write_text(newline.join(["value", "value", "value", "keep", ""]) * 2)
    tool_input = {
        "file_path": "app.py",
        "old_string": f"value{newline}value",
        "new_string": "item",
        "replace_all": True,
    }

    assert _run(tmp_path, tool_name="Edit", tool_input=tool_input) == {}
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": 4}


@pytest.mark.parametrize(("replace_all", "expected"), [(False, 3), (True, 5)])
def test_multi_edit_counts_replace_all_against_earlier_edits(
    tmp_path: Path, replace_all: bool, expected: int
) -> None:
    (tmp_path / "app.py").write_text("seed seed\nseed\nvalue\n")
    edits = [
        {"old_string": "seed", "new_string": "value", "replace_all": replace_all},
        {"old_string": "value", "new_string": "item", "replace_all": True},
    ]

    assert (
        _run(tmp_path, tool_name="MultiEdit", tool_input={"file_path": "app.py", "edits": edits})
        == {}
    )
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": expected}


def test_replace_all_counts_empty_old_string_as_one_occurrence(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("original\n" * 6)
    assert (
        _run(
            tmp_path,
            tool_name="Edit",
            tool_input={
                "file_path": "app.py",
                "old_string": "",
                "new_string": _lines(2),
                "replace_all": True,
            },
        )
        == {}
    )
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": 2}


def test_notebook_edit_counts_new_cell_lines_and_delete_is_free(tmp_path: Path) -> None:
    tool_input = {"notebook_path": "analysis.ipynb", "new_source": _lines(11)}
    assert _denial(_run(tmp_path, tool_name="NotebookEdit", tool_input=tool_input))
    assert (
        _run(tmp_path, tool_name="NotebookEdit", tool_input=tool_input | {"edit_mode": "delete"})
        == {}
    )
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": 0}


def test_missing_session_id_uses_only_call_line_count(tmp_path: Path) -> None:
    assert _edit(tmp_path, 10) == {}
    assert _edit(tmp_path, 10, session_id=None) == {}
    assert _denial(_edit(tmp_path, 11, session_id=None))
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": 10}


@pytest.mark.parametrize("obstacle", ["file", "symlink", "corrupt_count", "lock_directory"])
def test_unavailable_state_uses_only_call_line_count(tmp_path: Path, obstacle: str) -> None:
    path = tmp_path / STATE_FILE
    path.parent.parent.mkdir(parents=True)
    if obstacle == "file":
        path.parent.touch()
    elif obstacle == "symlink":
        (tmp_path / "other").mkdir()
        path.parent.symlink_to(tmp_path / "other", target_is_directory=True)
    elif obstacle == "lock_directory":
        path.parent.mkdir()
        path.with_name(f"{path.name}.lock").mkdir()
    else:
        path.parent.mkdir()
        path.write_text('{"cumulative": true}')
    assert _edit(tmp_path, 6, state_unavailable=True) == {}
    assert _edit(tmp_path, 6, state_unavailable=True) == {}
    assert "合計が 11 行" in _denial(_edit(tmp_path, 11, state_unavailable=True))
    if obstacle == "symlink":
        assert list((tmp_path / "other").iterdir()) == []


def test_symlinked_claude_directory_warns_only_for_edits_with_a_session(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    (project / ".claude").symlink_to(other, target_is_directory=True)

    for _ in range(2):
        assert _edit(project, 6, state_unavailable=True) == {}
    assert "合計が 11 行" in _denial(_edit(project, 11, state_unavailable=True))
    assert _edit(project, 6, session_id=None) == {}
    assert _run(project, "UserPromptSubmit", prompt="続けて") == {}
    assert list(other.iterdir()) == []


def test_failed_state_write_discards_preexisting_count(
    tmp_path: Path,
    guard: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _edit(tmp_path, 4) == {}

    def fail_to_write(*_args: object) -> None:
        raise PermissionError

    monkeypatch.setattr(guard, "_write_cumulative", fail_to_write)
    assert guard._accumulate_if_allowed(tmp_path, STATE_FILE.name, 3, 10) == 0
    assert capsys.readouterr() == ("", f"{STATE_UNAVAILABLE_WARNING}\n")
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": 4}


@pytest.mark.parametrize("disabled", [False, 0, "false", " OFF ", "No", "0", "Disabled"])
def test_disabling_in_local_settings_skips_edits(tmp_path: Path, disabled: object) -> None:
    _configure(tmp_path, {}, {"implementation_routing": {"enabled": disabled}})
    assert _edit(tmp_path, 20) == {}
    assert not (tmp_path / STATE_FILE).exists()


@pytest.mark.parametrize("disabled", [False, "false", " OFF ", "No", "0", "Disabled"])
def test_disabled_implementation_routing_section_skips_edits_and_resets(
    tmp_path: Path, disabled: object
) -> None:
    _configure(
        tmp_path,
        {"implementation_routing": {"enabled": True}},
        {"implementation_routing": disabled},
    )
    assert _edit(tmp_path, 20) == {}
    assert _run(tmp_path, "UserPromptSubmit", prompt="続けて") == {}
    assert not (tmp_path / STATE_FILE).exists()


@pytest.mark.parametrize("disabled", ["OfF", "0", "false", " No ", " DISABLED "])
def test_disabling_in_environment_skips_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, disabled: str
) -> None:
    monkeypatch.setenv("ORCHEX_IMPL_ROUTING", disabled)
    assert _edit(tmp_path, 20) == {}
    assert not (tmp_path / STATE_FILE).exists()


@pytest.mark.parametrize("invalid", ["1", -1, True, 1.5])
def test_invalid_limit_uses_default(tmp_path: Path, invalid: object) -> None:
    _configure(tmp_path, {"implementation_routing": {"max_direct_lines": invalid}})
    assert _edit(tmp_path, 10, warned_fields=("max_direct_lines",)) == {}
    assert "上限の 10 行" in _denial(_edit(tmp_path, 1, warned_fields=("max_direct_lines",)))


@pytest.mark.parametrize("invalid", [None, 1, 0.0, "invalid-value", []])
def test_invalid_enabled_warns_and_keeps_guard_active(tmp_path: Path, invalid: object) -> None:
    _configure(tmp_path, {"implementation_routing": {"enabled": invalid}})
    assert _denial(_edit(tmp_path, 11, warned_fields=("enabled",)))


@pytest.mark.parametrize("invalid", [[], "invalid-value", True, 0])
def test_invalid_implementation_routing_section_warns_and_uses_defaults(
    tmp_path: Path, invalid: object
) -> None:
    _configure(tmp_path, {"implementation_routing": invalid})
    reason = _denial(_edit(tmp_path, 11, warned_fields=("implementation_routing",)))
    assert 'subagent_type="backend-python-dev"' in reason
    assert "上限の 10 行" in reason


def test_null_implementation_routing_section_uses_defaults_without_warning(tmp_path: Path) -> None:
    _configure(tmp_path, {"implementation_routing": None})
    assert 'subagent_type="backend-python-dev"' in _denial(_edit(tmp_path, 11))


def test_old_config_works_with_default_mapping_even_with_local_yaml(tmp_path: Path) -> None:
    _configure(tmp_path, {"codex": {"enabled": True}}, {"codex": {"enabled": False}})
    assert 'subagent_type="backend-python-dev"' in _denial(_edit(tmp_path, 11))


def test_local_limit_keeps_base_extensions(tmp_path: Path) -> None:
    _configure(
        tmp_path,
        {"implementation_routing": {"extensions": {".py": "custom"}}},
        {"implementation_routing": {"max_direct_lines": 0}},
    )
    reason = _denial(_edit(tmp_path, 1))
    assert 'subagent_type="custom"' in reason
    assert "上限の 0 行" in reason


def test_local_paths_override_base_paths(tmp_path: Path) -> None:
    _configure(
        tmp_path,
        {"implementation_routing": {"paths": [{"pattern": "*.py", "agent": "base"}]}},
        {"implementation_routing": {"paths": [{"pattern": "src/**", "agent": "local"}]}},
    )
    reason = _denial(_edit(tmp_path, 11))
    assert 'subagent_type="local"' in reason
    assert "担当は implementation_routing の paths で決まりました。" in reason


def test_mixed_paths_and_extensions_keep_valid_entries_and_warn_once_per_field(
    tmp_path: Path,
) -> None:
    _configure(
        tmp_path,
        {
            "implementation_routing": {
                "paths": [
                    "invalid-path",
                    {"pattern": "src/**", "agent": "path-agent"},
                    {"pattern": "", "agent": "invalid-agent"},
                ],
                "extensions": {".PY": "extension-agent", "invalid-ext": "other", ".go": ""},
            },
        },
    )
    warned_fields = ("paths", "extensions")
    assert 'subagent_type="path-agent"' in _denial(_edit(tmp_path, 11, warned_fields=warned_fields))
    assert 'subagent_type="extension-agent"' in _denial(
        _edit(tmp_path, 11, "app.py", warned_fields=warned_fields)
    )


def test_all_invalid_extension_agents_warn_and_restore_default_table(tmp_path: Path) -> None:
    _configure(tmp_path, {"implementation_routing": {"extensions": {"py": "custom", ".go": 1}}})
    reason = _denial(_edit(tmp_path, 11, warned_fields=("extensions",)))
    assert 'subagent_type="backend-python-dev"' in reason
    assert "担当は implementation_routing の拡張子の表で決まりました。" in reason


def test_empty_extension_agent_table_overrides_defaults_without_warning(tmp_path: Path) -> None:
    _configure(tmp_path, {"implementation_routing": {"extensions": {}}})
    reason = _denial(_edit(tmp_path, 11))
    assert 'subagent_type="general-purpose"' in reason
    assert "担当は implementation_routing の既定の担当で決まりました。" in reason


@pytest.mark.parametrize("invalid_agent", ['invalid"agent\nsecret', " agent", "_agent", "a" * 65])
@pytest.mark.parametrize(
    ("field", "filename", "expected_agent"),
    [
        ("paths", "app.py", "backend-python-dev"),
        ("extensions", "app.py", "general-purpose"),
        ("default_agent", "app.rs", "general-purpose"),
        ("test_agent", "test_app.py", "tester"),
    ],
)
def test_invalid_agent_name_warns_without_echoing_the_value(
    tmp_path: Path, invalid_agent: str, field: str, filename: str, expected_agent: str
) -> None:
    overrides = {
        "paths": [{"pattern": "app.py", "agent": invalid_agent}],
        "extensions": {".py": invalid_agent, ".go": "backend-go-dev"},
    }
    _configure(tmp_path, {"implementation_routing": {field: overrides.get(field, invalid_agent)}})
    reason = _denial(_edit(tmp_path, 11, filename, warned_fields=(field,)))
    assert f'subagent_type="{expected_agent}"' in reason
    assert invalid_agent not in reason


@pytest.mark.parametrize(
    ("patterns", "filename"),
    [
        (["custom*.py", None, ""], "custom.py"),
        ([None, ""], "test_app.py"),
        ("custom*.py", "test_app.py"),
    ],
)
def test_invalid_test_patterns_warn_and_preserve_test_routing(
    tmp_path: Path, patterns: object, filename: str
) -> None:
    _configure(tmp_path, {"implementation_routing": {"test_patterns": patterns}})
    reason = _denial(_edit(tmp_path, 11, filename, warned_fields=("test_patterns",)))
    assert 'subagent_type="tester"' in reason
    assert "担当は implementation_routing のテストのパターンで決まりました。" in reason


@pytest.mark.parametrize(
    ("extensions", "filename"),
    [([".CuStOm", "invalid-ext", None], "app.CUSTOM"), ([None, ""], "app.py"), (".go", "app.py")],
)
def test_invalid_code_extensions_warn_and_preserve_code_detection(
    tmp_path: Path, extensions: object, filename: str
) -> None:
    _configure(tmp_path, {"implementation_routing": {"code_extensions": extensions}})
    assert _denial(_edit(tmp_path, 11, filename, warned_fields=("code_extensions",)))


def test_empty_lists_override_default_test_patterns_and_code_extensions(tmp_path: Path) -> None:
    _configure(tmp_path, {"implementation_routing": {"test_patterns": []}})
    assert 'subagent_type="backend-python-dev"' in _denial(_edit(tmp_path, 11, "test_app.py"))
    _configure(tmp_path, {"implementation_routing": {"code_extensions": []}})
    assert _edit(tmp_path, 11) == {}


def test_agent_resolution_prefers_first_path_match_then_tests(guard: ModuleType) -> None:
    settings = {
        "paths": [
            {"pattern": "server/*.py", "agent": "server-specialist"},
            {"pattern": "test_*.py", "agent": "python-specialist"},
        ]
    }
    resolve = guard.resolve_impl_agent
    assert resolve("server/pkg/test_app.py", settings, None) == "server-specialist"
    assert resolve("src/test_app.py", settings, None) == "python-specialist"
    for path in ("app_test.go", "app.test.tsx", "src/tests/helper.go", "__tests__/helper.jsx"):
        assert resolve(path, settings, None) == "tester"
    assert resolve("app.PY", settings, None) == "backend-python-dev"
    assert resolve("app.tsx", settings, None) == "frontend-dev"
    assert resolve("app.rs", settings, None) == "general-purpose"
    assert resolve("app.pyi", settings, None) == "general-purpose"


def test_path_override_keeps_namespaced_agent_absent_from_project_agents(tmp_path: Path) -> None:
    (tmp_path / ".claude/agents").mkdir(parents=True)
    agent = "Plugin2:python_dev.v1-".ljust(64, "a")
    _configure(
        tmp_path, {"implementation_routing": {"paths": [{"pattern": "*.py", "agent": agent}]}}
    )
    reason = _denial(_edit(tmp_path, 11))
    assert f'subagent_type="{agent}"' in reason
    assert "担当は implementation_routing の paths で決まりました。" in reason


@pytest.mark.parametrize(
    ("filename", "settings", "source"),
    [
        ("app.rs", {}, "default"),
        ("app.py", {"extensions": {".py": "general-purpose"}}, "extensions"),
        ("test_app.py", {"test_agent": "general-purpose"}, "test_patterns"),
    ],
)
def test_same_agent_fallback_preserves_original_source(
    guard: ModuleType, filename: str, settings: dict, source: str
) -> None:
    assert guard.resolve_impl_agent_with_source(filename, settings, set()) == (
        "general-purpose",
        source,
    )


def test_invalid_agent_config_fields_fall_back_independently(guard: ModuleType) -> None:
    settings = {
        "paths": [{"pattern": "*.go"}],
        "test_patterns": "*.py",
        "extensions": [".go"],
        "test_agent": "custom-tester",
    }
    assert guard.resolve_impl_agent("app.go", settings, None) == "backend-go-dev"
    assert guard.resolve_impl_agent("app_test.go", settings, None) == "custom-tester"


def test_installed_agent_requires_a_file_if_agents_directory_exists(tmp_path: Path) -> None:
    agents = tmp_path / ".claude/agents"
    agents.mkdir(parents=True)
    agent_file = agents / "backend-python-dev.md"
    agent_file.mkdir()
    assert 'subagent_type="general-purpose"' in _denial(_edit(tmp_path, 11))
    agent_file.rmdir()
    agent_file.touch()
    assert 'subagent_type="backend-python-dev"' in _denial(_edit(tmp_path, 11))


def test_missing_agent_uses_installed_default_or_general_purpose(tmp_path: Path) -> None:
    _configure(tmp_path, {"implementation_routing": {"default_agent": "custom-default"}})
    agents = tmp_path / ".claude/agents"
    agents.mkdir()
    default = agents / "custom-default.md"
    default.touch()

    reason = _denial(_edit(tmp_path, 11))
    assert 'subagent_type="custom-default"' in reason
    assert "表の担当が導入されていないため、既定の担当にしました。" in reason
    assert "担当は implementation_routing の既定の担当で決まりました。" in _denial(
        _edit(tmp_path, 11, "app.rs")
    )

    default.unlink()
    for path in ("app.py", "app.rs", "test_app.py"):
        reason = _denial(_edit(tmp_path, 11, path))
        assert 'subagent_type="general-purpose"' in reason
        assert "表の担当が導入されていないため、既定の担当にしました。" in reason


def test_audit_records_allow_deny_and_bash_without_payload_content(tmp_path: Path) -> None:
    _enable_audit(tmp_path)
    assert _edit(tmp_path, 6) == {}
    assert _denial(_edit(tmp_path, 5))
    assert (
        _run(tmp_path, tool_name="Bash", tool_input={"command": "cat > app.py <<'EOF'\nbody\nEOF"})
        == {}
    )
    assert _run(tmp_path, tool_name="Bash", tool_input={"command": "pytest -q"}) == {}

    events = _audit_events(tmp_path)
    assert [event["type"] for event in events] == ["impl_routing"] * 3
    common = {"agent": "backend-python-dev", "source": "extensions", "limit": 10, "ext": ".py"}
    assert [event["data"] for event in events] == [
        common
        | {"decision": "allow", "tool": "Edit", "lines": 6, "cumulative": 0, "path": "src/app.py"},
        common
        | {"decision": "deny", "tool": "Edit", "lines": 5, "cumulative": 6, "path": "src/app.py"},
        common
        | {"decision": "bash_write", "tool": "Bash", "lines": 0, "cumulative": 6, "path": "app.py"},
    ]
    assert json.loads((tmp_path / STATE_FILE).read_text()) == {"cumulative": 6}


@pytest.mark.parametrize(
    ("command", "target"),
    [
        ("printf x >>app.py", "app.py"),
        ("printf x > notes.md > app.py", "app.py"),
        ("printf x | tee -a 'my app.py'", "my app.py"),
        ("sed -i '' -e 's/a/b/' app.py", "app.py"),
        ("sed -i.bak 's/a/b/' app.py", "app.py"),
    ],
)
def test_bash_heuristics_log_target_only(tmp_path: Path, command: str, target: str) -> None:
    _enable_audit(tmp_path)
    assert _run(tmp_path, tool_name="Bash", tool_input={"command": command}) == {}
    [event] = _audit_events(tmp_path)
    assert event["data"]["decision"] == "bash_write"
    assert event["data"]["path"] == target
    assert not (tmp_path / STATE_FILE).exists()


@pytest.mark.parametrize(
    "command",
    [
        "D=/tmp/x; cat > $D/gen.py <<'EOF'\nprint(1)\nEOF",
        'printf x > "$SP/patch1.py"',
        "printf x > ${TMPDIR}/a.py",
        "printf x | tee $(mktemp).py",
        "printf x > ~/app.py",
        "cd /tmp/work && cat > load.py <<'EOF'\nprint(1)\nEOF",
        'cd "$SP" && printf x > a.py',
        "cd - && printf x > a.py",
        "cd .. && printf x > app.py",
        "cd /tmp/work\nprintf x > app.py",
        "sed -i '' 's/a/b/' $D/app.py",
        "if true; then cd /tmp/work; printf x > app.py; fi",
        "for d in a; do cd /tmp/work; printf x > app.py; done",
    ],
)
def test_bash_write_outside_project_is_not_recorded(tmp_path: Path, command: str) -> None:
    _enable_audit(tmp_path)
    assert _run(tmp_path, tool_name="Bash", tool_input={"command": command}) == {}
    assert _audit_events(tmp_path) == []
    assert not (tmp_path / STATE_FILE).exists()


@pytest.mark.parametrize(
    ("command", "target"),
    [
        ("cd src && printf x > app.py", "src/app.py"),
        ("printf x > app.py", "app.py"),
        ("cd /tmp/work && printf x > {project}/app.py", "app.py"),
        ("cd /tmp/work && cd {project} && printf x > app.py", "app.py"),
    ],
)
def test_bash_write_inside_project_is_recorded_with_cd_resolution(
    tmp_path: Path, command: str, target: str
) -> None:
    _enable_audit(tmp_path)
    command = command.replace("{project}", str(tmp_path))
    assert _run(tmp_path, tool_name="Bash", tool_input={"command": command}) == {}
    [event] = _audit_events(tmp_path)
    assert event["data"]["decision"] == "bash_write"
    assert event["data"]["path"] == target
    assert not (tmp_path / STATE_FILE).exists()


def test_disabling_route_audit_leaves_guard_active(tmp_path: Path) -> None:
    _enable_audit(tmp_path, enabled=False)
    assert _denial(_edit(tmp_path, 11))
    assert _audit_events(tmp_path) == []


@pytest.mark.parametrize("stdin", ["{", "null", "[]", '"str"'])
def test_malformed_stdin_allows_silently(tmp_path: Path, stdin: str) -> None:
    result = _invoke(tmp_path, stdin)
    assert result.stdout == result.stderr == ""


def _invoke_main(
    project: Path, guard: ModuleType, monkeypatch: pytest.MonkeyPatch, **payload: Any
) -> None:
    stdin = StringIO(json.dumps({"hook_event_name": "PreToolUse", "cwd": str(project)} | payload))
    monkeypatch.setattr(sys, "stdin", stdin)
    assert guard.main() is None


def _raise_unexpected_error(*_args: object) -> None:
    raise RuntimeError("unexpected error details")


@pytest.mark.parametrize("failing_function", ["load_cli_tools_config", "_count_edit_lines"])
def test_unexpected_error_allows_and_reports_only_exception_type(
    tmp_path: Path,
    guard: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failing_function: str,
) -> None:
    _configure(tmp_path, {"implementation_routing": {"enabled": "invalid-value"}})
    monkeypatch.setattr(guard, failing_function, _raise_unexpected_error)
    _invoke_main(tmp_path, guard, monkeypatch, tool_name="Edit", tool_input={"file_path": "app.py"})
    assert capsys.readouterr() == ("", "impl-routing-guard: RuntimeError\n")


@pytest.mark.parametrize(
    ("tool", "tool_input"),
    [
        ("Read", {"file_path": "app.py"}),
        ("Bash", {"command": "pytest -q"}),
        ("Edit", []),
        ("Edit", {"file_path": "../outside.py"}),
        ("NotebookEdit", {"notebook_path": ".claude/notes.ipynb"}),
    ],
)
def test_irrelevant_tool_calls_skip_config_loading(
    tmp_path: Path,
    guard: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool: str,
    tool_input: object,
) -> None:
    monkeypatch.setattr(guard, "load_cli_tools_config", _raise_unexpected_error)
    _invoke_main(tmp_path, guard, monkeypatch, tool_name=tool, tool_input=tool_input)
    assert capsys.readouterr() == ("", "")


def _age_state_entry(path: Path, *, days: int = 8) -> None:
    from time import time

    timestamp = time() - days * 24 * 60 * 60
    os.utime(path, (timestamp, timestamp), follow_symlinks=False)


@pytest.mark.parametrize("event", ["PreToolUse", "UserPromptSubmit"])
def test_lock_timeout_fails_open_with_existing_state(tmp_path: Path, event: str) -> None:
    import fcntl

    state_file = tmp_path / STATE_FILE
    state_file.parent.mkdir(parents=True)
    state_file.write_text('{"cumulative": 8}', encoding="utf-8")
    lock_file = state_file.with_suffix(".json.lock")
    lock_file.touch()
    _age_state_entry(state_file)
    _age_state_entry(lock_file)
    payload: dict[str, object] = {
        "hook_event_name": event,
        "cwd": str(tmp_path),
        "session_id": SESSION_ID,
    }
    if event == "PreToolUse":
        payload.update(
            tool_name="Edit",
            tool_input={"file_path": "app.py", "old_string": "", "new_string": _lines(5)},
        )
    else:
        payload["prompt"] = "続けて"

    with lock_file.open("r+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        started = perf_counter()
        result = _invoke(tmp_path, json.dumps(payload))
        elapsed = perf_counter() - started

    assert 1.5 <= elapsed < 6
    assert result.stdout == ""
    assert result.stderr == (f"{STATE_UNAVAILABLE_WARNING}\n" if event == "PreToolUse" else "")
    assert json.loads(state_file.read_text(encoding="utf-8")) == {"cumulative": 8}
    assert lock_file.is_file()


def test_lock_timeout_raises_under_contention_and_acquires_when_free(
    tmp_path: Path, guard: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fcntl

    monkeypatch.setattr(guard, "LOCK_TIMEOUT_SEC", 0.1)
    lock_file = tmp_path / f"{STATE_FILE.name}.lock"
    with guard._open_directory(tmp_path, ()) as directory_fd:
        with lock_file.open("w+b") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            with (
                pytest.raises(TimeoutError, match="^lock timeout$"),
                guard._lock_session(directory_fd, STATE_FILE.name),
            ):
                pytest.fail("保持中のロックを取得しました")

        with guard._lock_session(directory_fd, STATE_FILE.name), lock_file.open("r+b") as lock:
            with pytest.raises(BlockingIOError):
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _submit_prompt(project: Path, **payload: object) -> subprocess.CompletedProcess[str]:
    return _invoke(
        project,
        json.dumps({"hook_event_name": "UserPromptSubmit", "cwd": str(project)} | payload),
    )


def test_state_cleanup_removes_only_stale_other_sessions_and_orphan_locks(tmp_path: Path) -> None:
    current_state = tmp_path / STATE_FILE
    directory = current_state.parent
    directory.mkdir(parents=True)
    current_state.write_text('{"cumulative": 8}', encoding="utf-8")
    current_lock = current_state.with_suffix(".json.lock")
    old_state = directory / ("a" * 64 + ".json")
    old_state_with_fresh_lock = directory / ("b" * 64 + ".json")
    old_orphan_lock = directory / ("c" * 64 + ".json.lock")
    fresh_state = directory / ("d" * 64 + ".json")
    fresh_orphan_lock = directory / ("e" * 64 + ".json.lock")
    symlink = directory / ("f" * 64 + ".json")
    subdirectory = directory / ("0" * 64 + ".json")
    target = tmp_path / "target.json"
    target.write_text("保持する内容", encoding="utf-8")
    symlink.symlink_to(target)
    subdirectory.mkdir()
    stale_state_with_uppercase_lock = directory / ("1b" * 32 + ".json")
    unrelated = [
        directory / name
        for name in (
            "notes.json",
            "." + "a" * 32 + ".tmp",
            "BEEF" * 16 + ".json",
            "1B" * 32 + ".json.lock",
        )
    ]
    removed = [
        old_state,
        old_state.with_suffix(".json.lock"),
        old_state_with_fresh_lock,
        old_state_with_fresh_lock.with_suffix(".json.lock"),
        old_orphan_lock,
        stale_state_with_uppercase_lock,
    ]
    fresh = [fresh_state, fresh_state.with_suffix(".json.lock"), fresh_orphan_lock]
    for path in [current_lock, *removed, *fresh, *unrelated]:
        path.touch()
    for path in [current_state, current_lock, *removed, *unrelated, symlink, subdirectory, target]:
        _age_state_entry(path)
    for path in [*fresh, old_state_with_fresh_lock.with_suffix(".json.lock")]:
        _age_state_entry(path, days=1)

    result = _submit_prompt(tmp_path, session_id=SESSION_ID, prompt="続けて")

    assert result.stdout == result.stderr == ""
    assert set(directory.iterdir()) == {
        current_state,
        current_lock,
        symlink,
        subdirectory,
        *fresh,
        *unrelated,
    }
    assert json.loads(current_state.read_text(encoding="utf-8")) == {"cumulative": 0}
    assert symlink.is_symlink()
    assert target.read_text(encoding="utf-8") == "保持する内容"
    assert subdirectory.is_dir()


@pytest.mark.parametrize("skip_reason", ["harness", "disabled", "subagent"])
def test_state_cleanup_skips_nonhuman_or_disabled_prompts(tmp_path: Path, skip_reason: str) -> None:
    directory = (tmp_path / STATE_FILE).parent
    directory.mkdir(parents=True)
    stale_state = directory / ("a" * 64 + ".json")
    stale_state.touch()
    _age_state_entry(stale_state)
    payload = {"session_id": SESSION_ID, "prompt": "続けて"}
    if skip_reason == "harness":
        payload["prompt"] = "<task-notification>完了</task-notification>"
    elif skip_reason == "disabled":
        _configure(tmp_path, {}, {"implementation_routing": {"enabled": False}})
    else:
        payload["agent_id"] = "subagent"

    result = _submit_prompt(tmp_path, **payload)

    assert result.stdout == result.stderr == ""
    assert list(directory.iterdir()) == [stale_state]


def test_state_cleanup_runs_without_session_id(tmp_path: Path) -> None:
    stale_state = tmp_path / STATE_FILE
    stale_state.parent.mkdir(parents=True)
    stale_state.touch()
    _age_state_entry(stale_state)

    result = _submit_prompt(tmp_path, prompt="続けて")

    assert result.stdout == result.stderr == ""
    assert list(stale_state.parent.iterdir()) == []


def test_state_cleanup_does_not_follow_symlinked_directory(tmp_path: Path) -> None:
    target = tmp_path / "other"
    target.mkdir()
    stale_state = target / ("a" * 64 + ".json")
    stale_state.touch()
    _age_state_entry(stale_state)
    directory = (tmp_path / STATE_FILE).parent
    directory.parent.mkdir(parents=True)
    directory.symlink_to(target, target_is_directory=True)

    result = _submit_prompt(tmp_path, session_id=SESSION_ID, prompt="続けて")

    assert result.stdout == result.stderr == ""
    assert directory.is_symlink()
    assert list(target.iterdir()) == [stale_state]


def test_impl_defaults_match_cli_tools_yaml(guard: ModuleType) -> None:
    from route_config import (
        DEFAULT_IMPL_AGENT,
        DEFAULT_IMPL_CODE_EXTENSIONS,
        DEFAULT_IMPL_EXTENSION_AGENTS,
        DEFAULT_IMPL_MAX_DIRECT_LINES,
        DEFAULT_IMPL_TEST_AGENT,
        DEFAULT_IMPL_TEST_PATTERNS,
    )

    config = REPO_ROOT / "packages/agent-routing/config/cli-tools.yaml"
    settings = yaml.safe_load(config.read_text(encoding="utf-8"))["implementation_routing"]
    assert settings["enabled"] is True
    assert settings["max_direct_lines"] == DEFAULT_IMPL_MAX_DIRECT_LINES
    assert settings["default_agent"] == DEFAULT_IMPL_AGENT
    assert settings["test_agent"] == DEFAULT_IMPL_TEST_AGENT
    extensions = settings["code_extensions"]
    assert set(extensions) == DEFAULT_IMPL_CODE_EXTENSIONS
    assert len(extensions) == len(set(extensions))
    assert tuple(settings["test_patterns"]) == DEFAULT_IMPL_TEST_PATTERNS
    assert settings["extensions"] == DEFAULT_IMPL_EXTENSION_AGENTS
    assert settings["paths"] == []


def test_state_cleanup_keeps_old_lock_when_state_is_fresh(tmp_path: Path) -> None:
    directory = (tmp_path / STATE_FILE).parent
    directory.mkdir(parents=True)
    fresh_state = directory / ("a" * 64 + ".json")
    old_lock = fresh_state.with_suffix(".json.lock")
    fresh_state.write_text('{"cumulative": 8}', encoding="utf-8")
    old_lock.touch()
    _age_state_entry(fresh_state, days=1)
    _age_state_entry(old_lock, days=8)

    result = _submit_prompt(tmp_path, session_id=SESSION_ID, prompt="続けて")

    assert result.stdout == result.stderr == ""
    assert fresh_state.is_file()
    assert old_lock.is_file()


def test_state_cleanup_skips_session_whose_lock_is_held(tmp_path: Path) -> None:
    import fcntl

    directory = (tmp_path / STATE_FILE).parent
    directory.mkdir(parents=True)
    state_file = directory / ("a" * 64 + ".json")
    lock_file = state_file.with_suffix(".json.lock")
    state_file.write_text('{"cumulative": 8}', encoding="utf-8")
    lock_file.touch()
    _age_state_entry(state_file)
    _age_state_entry(lock_file)

    with lock_file.open("r+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        started = perf_counter()
        result = _submit_prompt(tmp_path, session_id=SESSION_ID, prompt="続けて")
        elapsed = perf_counter() - started
        assert os.path.samestat(lock_file.stat(), os.fstat(lock.fileno()))

    assert elapsed < 1.0
    assert result.stdout == result.stderr == ""
    assert json.loads(state_file.read_text(encoding="utf-8")) == {"cumulative": 8}


def test_state_cleanup_keeps_state_refreshed_before_unlink(
    tmp_path: Path, guard: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    from collections.abc import Iterator
    from contextlib import contextmanager

    directory = (tmp_path / STATE_FILE).parent
    directory.mkdir(parents=True)
    state_file = directory / ("a" * 64 + ".json")
    lock_file = state_file.with_suffix(".json.lock")
    state_file.write_text('{"cumulative": 8}', encoding="utf-8")
    lock_file.touch()
    _age_state_entry(state_file)
    stale_mtime = state_file.stat().st_mtime_ns
    lock_session = guard._lock_session

    @contextmanager
    def refresh_state_after_lock(
        directory_fd: int, state_name: str, *, timeout: float | None = None
    ) -> Iterator[int]:
        with lock_session(directory_fd, state_name, timeout=timeout) as lock_fd:
            _age_state_entry(state_file, days=1)
            yield lock_fd

    monkeypatch.setattr(guard, "_lock_session", refresh_state_after_lock)
    guard._remove_stale_state(tmp_path, STATE_FILE.name)

    assert state_file.stat().st_mtime_ns > stale_mtime
    assert json.loads(state_file.read_text(encoding="utf-8")) == {"cumulative": 8}
    assert lock_file.is_file()


def test_lock_timeout_retries_when_lock_file_is_replaced(
    tmp_path: Path, guard: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fcntl

    lock_file = tmp_path / f"{STATE_FILE.name}.lock"
    flock = fcntl.flock
    acquisitions = 0

    def replace_lock_after_first_acquisition(lock_fd: int, operation: int) -> None:
        nonlocal acquisitions
        flock(lock_fd, operation)
        acquisitions += 1
        if acquisitions == 1:
            lock_file.unlink()
            lock_file.touch()

    monkeypatch.setattr(fcntl, "flock", replace_lock_after_first_acquisition)

    with (
        guard._open_directory(tmp_path, ()) as directory_fd,
        guard._lock_session(directory_fd, STATE_FILE.name) as lock_fd,
    ):
        assert os.path.samestat(lock_file.stat(), os.fstat(lock_fd))
        assert acquisitions == 2
