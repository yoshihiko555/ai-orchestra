"""context_store.py のユニットテスト。"""

from __future__ import annotations

import json
from pathlib import Path

from tests.module_loader import load_module

context_store = load_module("context_store", "packages/core/hooks/context_store.py")

init_context_dir = context_store.init_context_dir
write_entry = context_store.write_entry
read_entries = context_store.read_entries
update_working_context = context_store.update_working_context
read_working_context = context_store.read_working_context
cleanup_session = context_store.cleanup_session


def _session_dir(project_dir: Path) -> Path:
    return project_dir / ".claude" / "context" / "session"


def _entries_dir(project_dir: Path) -> Path:
    return _session_dir(project_dir) / "entries"


def _shared_dir(project_dir: Path) -> Path:
    return project_dir / ".claude" / "context" / "shared"


def _working_context_path(project_dir: Path) -> Path:
    return _shared_dir(project_dir) / "working-context.json"


class TestInitContextDir:
    def test_creates_required_directories(self, tmp_path: Path) -> None:
        init_context_dir(str(tmp_path))

        assert _entries_dir(tmp_path).is_dir()
        assert _shared_dir(tmp_path).is_dir()

    def test_creates_meta_json(self, tmp_path: Path) -> None:
        init_context_dir(str(tmp_path))

        meta_path = _session_dir(tmp_path) / "meta.json"
        assert meta_path.is_file()
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        assert "session_id" in data
        assert "started_at" in data

    def test_idempotent_does_not_overwrite_meta(self, tmp_path: Path) -> None:
        init_context_dir(str(tmp_path))
        meta_path = _session_dir(tmp_path) / "meta.json"
        first_id = json.loads(meta_path.read_text(encoding="utf-8"))["session_id"]

        init_context_dir(str(tmp_path))

        second_id = json.loads(meta_path.read_text(encoding="utf-8"))["session_id"]
        assert first_id == second_id

    def test_idempotent_does_not_raise_when_dirs_exist(self, tmp_path: Path) -> None:
        init_context_dir(str(tmp_path))

        init_context_dir(str(tmp_path))


class TestWriteEntry:
    def test_writes_entry_file(self, tmp_path: Path) -> None:
        agent_id = "tester"
        data = {"agent_id": agent_id, "task_name": "run tests", "summary": "all passed"}

        write_entry(str(tmp_path), agent_id, data)

        entries = list(_entries_dir(tmp_path).glob(f"{agent_id}_*.json"))
        assert len(entries) == 1
        stored = json.loads(entries[0].read_text(encoding="utf-8"))
        assert stored["agent_id"] == agent_id
        assert stored["task_name"] == "run tests"

    def test_creates_entries_dir_if_missing(self, tmp_path: Path) -> None:
        agent_id = "backend-python-dev"

        write_entry(str(tmp_path), agent_id, {"key": "value"})

        entries = list(_entries_dir(tmp_path).glob(f"{agent_id}_*.json"))
        assert len(entries) == 1

    def test_does_not_overwrite_existing_entry(self, tmp_path: Path) -> None:
        agent_id = "debugger"
        write_entry(str(tmp_path), agent_id, {"summary": "first"})

        write_entry(str(tmp_path), agent_id, {"summary": "second"})

        entries = list(_entries_dir(tmp_path).glob(f"{agent_id}_*.json"))
        assert len(entries) == 2
        summaries = {json.loads(e.read_text(encoding="utf-8"))["summary"] for e in entries}
        assert summaries == {"first", "second"}

    def test_sanitizes_agent_id_for_filename(self, tmp_path: Path) -> None:
        agent_id = "../unsafe agent id"

        write_entry(str(tmp_path), agent_id, {"summary": "safe"})

        entries = list(_entries_dir(tmp_path).glob("*.json"))
        assert len(entries) == 1
        assert entries[0].name.startswith("unsafe-agent-id_")


class TestReadEntries:
    def test_returns_empty_list_when_no_entries_dir(self, tmp_path: Path) -> None:
        result = read_entries(str(tmp_path))

        assert result == []

    def test_returns_all_entries(self, tmp_path: Path) -> None:
        write_entry(str(tmp_path), "agent-a", {"summary": "a"})
        write_entry(str(tmp_path), "agent-b", {"summary": "b"})

        result = read_entries(str(tmp_path))

        assert len(result) == 2
        summaries = {e["summary"] for e in result}
        assert summaries == {"a", "b"}

    def test_skips_non_json_files(self, tmp_path: Path) -> None:
        init_context_dir(str(tmp_path))
        (_entries_dir(tmp_path) / "notes.txt").write_text("ignore me", encoding="utf-8")
        write_entry(str(tmp_path), "agent-c", {"summary": "c"})

        result = read_entries(str(tmp_path))

        assert len(result) == 1

    def test_skips_invalid_json_files(self, tmp_path: Path) -> None:
        init_context_dir(str(tmp_path))
        (_entries_dir(tmp_path) / "bad.json").write_text("not-json", encoding="utf-8")
        write_entry(str(tmp_path), "agent-d", {"summary": "d"})

        result = read_entries(str(tmp_path))

        assert len(result) == 1
        assert result[0]["summary"] == "d"

    def test_returns_empty_list_for_empty_entries_dir(self, tmp_path: Path) -> None:
        init_context_dir(str(tmp_path))

        result = read_entries(str(tmp_path))

        assert result == []


class TestUpdateWorkingContext:
    def test_creates_working_context_file(self, tmp_path: Path) -> None:
        update_working_context(str(tmp_path), {"current_phase": "phase-1"})

        assert _working_context_path(tmp_path).is_file()

    def test_adds_modified_files(self, tmp_path: Path) -> None:
        update_working_context(str(tmp_path), {"modified_files": ["src/foo.py"]})

        ctx = json.loads(_working_context_path(tmp_path).read_text(encoding="utf-8"))
        assert "src/foo.py" in ctx["modified_files"]

    def test_deduplicates_modified_files(self, tmp_path: Path) -> None:
        update_working_context(str(tmp_path), {"modified_files": ["src/foo.py"]})

        update_working_context(str(tmp_path), {"modified_files": ["src/foo.py", "src/bar.py"]})

        ctx = json.loads(_working_context_path(tmp_path).read_text(encoding="utf-8"))
        assert ctx["modified_files"].count("src/foo.py") == 1
        assert "src/bar.py" in ctx["modified_files"]

    def test_updates_existing_scalar_field(self, tmp_path: Path) -> None:
        update_working_context(str(tmp_path), {"current_phase": "phase-1"})

        update_working_context(str(tmp_path), {"current_phase": "phase-2"})

        ctx = json.loads(_working_context_path(tmp_path).read_text(encoding="utf-8"))
        assert ctx["current_phase"] == "phase-2"

    def test_updates_updated_at_timestamp(self, tmp_path: Path) -> None:
        update_working_context(str(tmp_path), {"current_phase": "x"})

        ctx = json.loads(_working_context_path(tmp_path).read_text(encoding="utf-8"))
        assert "updated_at" in ctx
        assert ctx["updated_at"]


class TestReadWorkingContext:
    def test_returns_empty_dict_when_no_file(self, tmp_path: Path) -> None:
        result = read_working_context(str(tmp_path))

        assert result == {}

    def test_returns_stored_context(self, tmp_path: Path) -> None:
        update_working_context(str(tmp_path), {"current_phase": "phase-3"})

        result = read_working_context(str(tmp_path))

        assert result["current_phase"] == "phase-3"

    def test_returns_modified_files(self, tmp_path: Path) -> None:
        update_working_context(str(tmp_path), {"modified_files": ["a.py", "b.py"]})

        result = read_working_context(str(tmp_path))

        assert set(result["modified_files"]) == {"a.py", "b.py"}


class TestCleanupSession:
    def test_removes_session_directory(self, tmp_path: Path) -> None:
        init_context_dir(str(tmp_path))
        assert _session_dir(tmp_path).is_dir()

        cleanup_session(str(tmp_path))

        assert not _session_dir(tmp_path).exists()

    def test_removes_working_context_file(self, tmp_path: Path) -> None:
        update_working_context(str(tmp_path), {"current_phase": "x"})
        assert _working_context_path(tmp_path).is_file()

        cleanup_session(str(tmp_path))

        assert not _working_context_path(tmp_path).exists()
        assert _shared_dir(tmp_path).is_dir()

    def test_does_not_raise_when_already_clean(self, tmp_path: Path) -> None:
        cleanup_session(str(tmp_path))

    def test_shared_dir_remains_after_cleanup(self, tmp_path: Path) -> None:
        init_context_dir(str(tmp_path))

        cleanup_session(str(tmp_path))

        assert _shared_dir(tmp_path).is_dir()
