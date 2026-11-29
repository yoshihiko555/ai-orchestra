"""Stop 入力の last_assistant_message を確認する hook の契約テスト。"""

from __future__ import annotations

import builtins
import io
import json
import logging
import sys
from pathlib import Path

import pytest

from tests.module_loader import REPO_ROOT, load_module


def _entry(content: object, **fields: object) -> dict:
    return {"type": "assistant", "message": {"role": "assistant", "content": content}, **fields}


def _tool() -> list[dict]:
    return [{"type": "tool_use", "id": "call-example", "name": "Bash", "input": {}}]


def _write_transcript(project: Path, entries: list[object]) -> Path:
    path = project / "transcript.jsonl"
    path.write_text(
        "".join(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries),
        encoding="utf-8",
    )
    return path


def _watch_transcript_opens(hook, path: Path, monkeypatch) -> list:
    original_open = builtins.open
    opened = []

    def tracked_open(filename, *args, **kwargs):
        if filename in (path, str(path)):
            opened.append(filename)
        return original_open(filename, *args, **kwargs)

    monkeypatch.setattr(hook, "open", tracked_open, raising=False)
    monkeypatch.setattr(builtins, "open", tracked_open)
    monkeypatch.setattr(io, "open", tracked_open)
    return opened


def _write_config(project: Path, features: dict, *, local: bool = False) -> None:
    directory = project / ".claude" / "config" / "quality-gates"
    directory.mkdir(parents=True, exist_ok=True)
    filename = "quality-gates.local.json" if local else "quality-gates.json"
    (directory / filename).write_text(json.dumps({"features": features}), encoding="utf-8")


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.setenv("AI_ORCHESTRA_DIR", str(REPO_ROOT))
    _write_config(
        tmp_path,
        {"quality_gate": {"enabled": True}, "final_text_enforcer": {"enabled": True}},
    )
    return tmp_path


@pytest.fixture
def hook(project, monkeypatch):
    for package in ("core", "quality-gates"):
        monkeypatch.syspath_prepend(str(REPO_ROOT / "packages" / package / "hooks"))
    return load_module("final_text_enforcer", "packages/quality-gates/hooks/final-text-enforcer.py")


def _invoke(hook, project, monkeypatch, capsys, **overrides):
    payload = {
        "cwd": str(project),
        "stop_hook_active": False,
        "transcript_path": str(project / "transcript.jsonl"),
        **overrides,
    }
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    try:
        hook.main()
    except SystemExit as exc:
        assert exc.code in (None, 0)
    return capsys.readouterr()


def _assert_block(captured):
    assert captured.out, "空の last_assistant_message に対する block 出力がありません"
    assert json.loads(captured.out) == {
        "decision": "block",
        "reason": (
            "最後の assistant メッセージにテキストがありません。"
            "端末に最後のテキストが表示されないことがあるため、"
            "結果の要約を最後のテキストとして出してから終了してください。"
        ),
    }
    assert captured.err == ""


@pytest.mark.parametrize("message", ["", " \n\t", "\u3000"])
def test_blocks_empty_or_whitespace_text(hook, project, monkeypatch, capsys, message):
    path = _write_transcript(project, [_entry([{"type": "text", "text": "以前の応答"}])])
    opened = _watch_transcript_opens(hook, path, monkeypatch)

    captured = _invoke(hook, project, monkeypatch, capsys, last_assistant_message=message)

    _assert_block(captured)
    assert opened == []


@pytest.mark.parametrize("message", ["完了しました", " \n 完了しました\t "])
def test_passes_non_empty_last_assistant_message(hook, project, monkeypatch, capsys, message):
    captured = _invoke(hook, project, monkeypatch, capsys, last_assistant_message=message)

    assert captured.out == ""
    assert captured.err == ""


def test_missing_last_assistant_message_does_not_open_transcript(
    hook, project, monkeypatch, capsys
):
    path = _write_transcript(project, [_entry(_tool())])
    opened = _watch_transcript_opens(hook, path, monkeypatch)

    captured = _invoke(hook, project, monkeypatch, capsys)

    assert captured.out == ""
    assert captured.err == ""
    assert opened == []


@pytest.mark.parametrize(
    "message",
    [None, 0, 42, [], ["完了"], {}, {"text": "完了"}, False],
    ids=["null", "zero", "number", "empty-array", "array", "empty-object", "object", "boolean"],
)
def test_non_string_last_assistant_message_does_not_open_transcript(
    hook, project, monkeypatch, capsys, message
):
    path = _write_transcript(project, [_entry(_tool())])
    opened = _watch_transcript_opens(hook, path, monkeypatch)

    captured = _invoke(hook, project, monkeypatch, capsys, last_assistant_message=message)

    assert captured.out == ""
    assert captured.err == ""
    assert opened == []


def test_passes_text_when_transcript_ends_with_thinking(hook, project, monkeypatch, capsys):
    path = _write_transcript(
        project,
        [_entry([{"type": "thinking", "thinking": "処理中"}], stop_reason="end_turn")],
    )
    opened = _watch_transcript_opens(hook, path, monkeypatch)

    captured = _invoke(hook, project, monkeypatch, capsys, last_assistant_message="完了しました")

    assert captured.out == ""
    assert captured.err == ""
    assert opened == []


def test_passes_text_when_transcript_ends_with_tool_call(hook, project, monkeypatch, capsys):
    path = _write_transcript(project, [_entry(_tool())])
    opened = _watch_transcript_opens(hook, path, monkeypatch)

    captured = _invoke(
        hook, project, monkeypatch, capsys, last_assistant_message="確認が終わりました"
    )

    assert captured.out == ""
    assert captured.err == ""
    assert opened == []


def test_empty_message_blocks_with_null_transcript_path(hook, project, monkeypatch, capsys):
    captured = _invoke(
        hook, project, monkeypatch, capsys, last_assistant_message="", transcript_path=None
    )

    _assert_block(captured)


def test_reentry_does_not_block(hook, project, monkeypatch, capsys):
    _write_transcript(project, [_entry(_tool())])

    captured = _invoke(
        hook, project, monkeypatch, capsys, last_assistant_message="", stop_hook_active=True
    )

    assert captured.out == ""
    assert captured.err == ""


@pytest.mark.parametrize("agent_id", ["worker-example", " worker-example "])
def test_subagent_does_not_block(hook, project, monkeypatch, capsys, agent_id):
    _write_transcript(project, [_entry(_tool())])

    captured = _invoke(
        hook, project, monkeypatch, capsys, last_assistant_message="", agent_id=agent_id
    )

    assert captured.out == ""
    assert captured.err == ""


@pytest.mark.parametrize("agent_id", [None, "", "   ", 7])
def test_main_agent_is_not_suppressed_by_agent_type_or_invalid_id(
    hook, project, monkeypatch, capsys, agent_id
):
    _write_transcript(project, [_entry(_tool())])

    captured = _invoke(
        hook,
        project,
        monkeypatch,
        capsys,
        last_assistant_message="",
        agent_id=agent_id,
        agent_type="tester",
    )

    _assert_block(captured)


@pytest.mark.parametrize("local", [False, True])
def test_feature_disable_uses_real_config_loader(hook, project, monkeypatch, capsys, local):
    _write_config(project, {"final_text_enforcer": {"enabled": False}}, local=local)
    _write_transcript(project, [_entry(_tool())])

    captured = _invoke(hook, project, monkeypatch, capsys, last_assistant_message="")

    assert captured.out == ""
    assert captured.err == ""


@pytest.mark.parametrize("local", [False, True])
def test_quality_gate_disable_uses_real_config_loader(hook, project, monkeypatch, capsys, local):
    _write_config(project, {"quality_gate": {"enabled": False}}, local=local)
    _write_transcript(project, [_entry(_tool())])

    captured = _invoke(hook, project, monkeypatch, capsys, last_assistant_message="")

    assert captured.out == ""
    assert captured.err == ""


@pytest.mark.parametrize("features", [{"quality_gate": {"enabled": True}}, {}])
def test_unsynced_feature_defaults_to_enabled(hook, project, monkeypatch, capsys, features):
    _write_config(project, features)

    _assert_block(_invoke(hook, project, monkeypatch, capsys, last_assistant_message=""))


def test_unexpected_exception_fails_open(hook, project, monkeypatch, capsys):
    def unavailable(_project_dir):
        raise RuntimeError("config unavailable")

    monkeypatch.setattr(hook, "load_quality_gates_config", unavailable)

    captured = _invoke(hook, project, monkeypatch, capsys, last_assistant_message="")

    assert captured.out == ""
    assert "Hook error" in captured.err


def test_block_reason_is_fixed_and_message_is_not_persisted(hook, project, monkeypatch, capsys):
    before = {p.relative_to(project): p.read_bytes() for p in project.rglob("*") if p.is_file()}

    for message in (" \n\t", "\t\u3000 "):
        captured = _invoke(hook, project, monkeypatch, capsys, last_assistant_message=message)

        _assert_block(captured)
        assert {
            p.relative_to(project): p.read_bytes() for p in project.rglob("*") if p.is_file()
        } == before


def test_non_empty_message_is_not_logged_or_persisted(hook, project, monkeypatch, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    message = "応答本文の目印α 本文の別の目印β"
    before = {p.relative_to(project): p.read_bytes() for p in project.rglob("*") if p.is_file()}

    captured = _invoke(hook, project, monkeypatch, capsys, last_assistant_message=message)

    assert captured.out == ""
    assert captured.err == ""
    for record in caplog.records:
        for marker in message.split():
            assert marker not in record.getMessage()
    assert {
        p.relative_to(project): p.read_bytes() for p in project.rglob("*") if p.is_file()
    } == before
