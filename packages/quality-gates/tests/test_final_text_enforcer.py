"""最後の assistant メッセージを確認する Stop hook の契約テスト。"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

from tests.module_loader import REPO_ROOT, load_module


def _entry(role: str, content: object, **fields: object) -> dict:
    return {"type": role, "message": {"role": role, "content": content}, **fields}


def _text(text: str) -> list[dict]:
    return [{"type": "text", "text": text}]


def _tool(name: str = "Bash") -> list[dict]:
    return [{"type": "tool_use", "id": "call-example", "name": name, "input": {}}]


def _write_transcript(project: Path, entries: list[object]) -> Path:
    path = project / "transcript.jsonl"
    path.write_text(
        "".join(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries),
        encoding="utf-8",
    )
    return path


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


def _assert_block(hook, captured):
    result = json.loads(captured.out)
    assert result == {"decision": "block", "reason": hook.BLOCK_REASON}
    assert isinstance(result["reason"], str) and result["reason"].strip()
    assert captured.err == ""


def test_blocks_latest_tool_call_after_earlier_text(hook, project, monkeypatch, capsys):
    _write_transcript(
        project,
        [
            _entry("user", "質問"),
            _entry("assistant", _text("調べます")),
            _entry("assistant", _tool()),
            _entry(
                "user", [{"type": "tool_result", "tool_use_id": "call-example", "content": "ok"}]
            ),
        ],
    )

    _assert_block(hook, _invoke(hook, project, monkeypatch, capsys))


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_blocks_empty_or_whitespace_text(hook, project, monkeypatch, capsys, text):
    _write_transcript(project, [_entry("user", "質問"), _entry("assistant", _text(text))])

    _assert_block(hook, _invoke(hook, project, monkeypatch, capsys))


def test_passes_final_text_after_previous_turn_tool_call(hook, project, monkeypatch, capsys):
    _write_transcript(
        project,
        [
            _entry("assistant", _tool()),
            _entry("user", "次の質問"),
            _entry("assistant", _text("完了しました")),
        ],
    )

    assert _invoke(hook, project, monkeypatch, capsys).out == ""


@pytest.mark.parametrize("content", ["完了しました", _text("完了しました")])
def test_passes_non_empty_text_content(hook, project, monkeypatch, capsys, content):
    _write_transcript(project, [_entry("assistant", content)])

    assert _invoke(hook, project, monkeypatch, capsys).out == ""


def test_does_not_inspect_previous_turn_when_current_turn_has_no_assistant(
    hook, project, monkeypatch, capsys
):
    _write_transcript(project, [_entry("assistant", _tool()), _entry("user", "次の質問")])

    assert _invoke(hook, project, monkeypatch, capsys).out == ""


def test_ignores_sidechain_and_metadata_after_main_assistant(hook, project, monkeypatch, capsys):
    _write_transcript(
        project,
        [
            _entry("assistant", _tool()),
            _entry("assistant", _text("別エージェントの結果"), isSidechain=True),
            {"type": "system", "subtype": "turn_duration", "durationMs": 10},
        ],
    )

    _assert_block(hook, _invoke(hook, project, monkeypatch, capsys))


def test_reentry_does_not_block(hook, project, monkeypatch, capsys):
    _write_transcript(project, [_entry("assistant", _tool())])

    assert _invoke(hook, project, monkeypatch, capsys, stop_hook_active=True).out == ""


@pytest.mark.parametrize("agent_id", ["worker-example", " worker-example "])
def test_subagent_does_not_block(hook, project, monkeypatch, capsys, agent_id):
    _write_transcript(project, [_entry("assistant", _tool())])

    assert _invoke(hook, project, monkeypatch, capsys, agent_id=agent_id).out == ""


@pytest.mark.parametrize("agent_id", [None, "", "   ", 7])
def test_main_agent_is_not_suppressed_by_agent_type_or_invalid_id(
    hook, project, monkeypatch, capsys, agent_id
):
    _write_transcript(project, [_entry("assistant", _tool())])

    _assert_block(
        hook,
        _invoke(hook, project, monkeypatch, capsys, agent_id=agent_id, agent_type="tester"),
    )


def test_missing_transcript_path_does_not_block(hook, project, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"cwd": str(project)})))

    hook.main()

    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("path_kind", ["missing", "directory"])
def test_unreadable_transcript_does_not_block(hook, project, monkeypatch, capsys, path_kind):
    path = project / "missing.jsonl" if path_kind == "missing" else project

    assert _invoke(hook, project, monkeypatch, capsys, transcript_path=str(path)).out == ""


@pytest.mark.parametrize(
    "invalid",
    [
        "not-json",
        '{"type":',
        "[]",
        '{"type":"assistant","message":null}',
        '{"type":"assistant","message":{"content":17}}',
    ],
)
def test_malformed_tail_does_not_reuse_earlier_assistant(
    hook, project, monkeypatch, capsys, invalid
):
    path = _write_transcript(project, [_entry("assistant", _tool())])
    with path.open("a", encoding="utf-8") as stream:
        stream.write(invalid + "\n")

    assert _invoke(hook, project, monkeypatch, capsys).out == ""


def test_empty_transcript_does_not_block(hook, project, monkeypatch, capsys):
    _write_transcript(project, [])

    assert _invoke(hook, project, monkeypatch, capsys).out == ""


def test_malformed_line_before_latest_assistant_does_not_block(hook, project, monkeypatch, capsys):
    path = _write_transcript(project, [_entry("assistant", _tool())])
    path.write_text("not-json\n" + path.read_text(encoding="utf-8"), encoding="utf-8")

    assert _invoke(hook, project, monkeypatch, capsys).out == ""


@pytest.mark.parametrize("local", [False, True])
def test_feature_disable_uses_real_config_loader(hook, project, monkeypatch, capsys, local):
    _write_config(project, {"final_text_enforcer": {"enabled": False}}, local=local)
    _write_transcript(project, [_entry("assistant", _tool())])

    assert _invoke(hook, project, monkeypatch, capsys).out == ""


def test_quality_gate_disable_uses_real_config_loader(hook, project, monkeypatch, capsys):
    _write_config(
        project,
        {"quality_gate": {"enabled": False}, "final_text_enforcer": {"enabled": True}},
    )
    _write_transcript(project, [_entry("assistant", _tool())])

    assert _invoke(hook, project, monkeypatch, capsys).out == ""


def test_unsynced_feature_defaults_to_enabled(hook, project, monkeypatch, capsys):
    _write_config(project, {"quality_gate": {"enabled": True}})
    _write_transcript(project, [_entry("assistant", _tool())])

    _assert_block(hook, _invoke(hook, project, monkeypatch, capsys))


def test_unexpected_exception_fails_open(hook, project, monkeypatch, capsys):
    def unavailable(_project_dir):
        raise RuntimeError("config unavailable")

    monkeypatch.setattr(hook, "load_quality_gates_config", unavailable)
    _write_transcript(project, [_entry("assistant", _tool())])

    captured = _invoke(hook, project, monkeypatch, capsys)

    assert captured.out == ""
    assert "Hook error" in captured.err


@pytest.mark.parametrize("has_text", [False, True])
def test_large_transcript_reads_only_bounded_tail(hook, project, monkeypatch, capsys, has_text):
    limit = hook.TAIL_READ_BYTES
    path = _write_transcript(
        project,
        [
            _entry("user", "前半" * limit),
            _entry("assistant", _text("完了") if has_text else _tool()),
        ],
    )
    data = path.read_bytes()
    reads = []

    class MeasuredFile(io.BytesIO):
        def read(self, size=-1):
            start = self.tell()
            result = super().read(size)
            reads.append((start, size, len(result)))
            return result

    def measured_open(filename, mode="r", **kwargs):
        assert Path(filename) == path
        assert mode == "rb"
        return MeasuredFile(data)

    monkeypatch.setattr(hook, "open", measured_open, raising=False)

    captured = _invoke(hook, project, monkeypatch, capsys)

    if has_text:
        assert captured.out == ""
    else:
        _assert_block(hook, captured)
    assert reads
    assert all(start >= len(data) - limit and 0 <= size <= limit for start, size, _ in reads)
    assert sum(length for _, _, length in reads) <= limit


def test_block_reason_is_fixed_and_transcript_is_not_persisted(hook, project, monkeypatch, capsys):
    outputs = []
    for marker in ("会話の目印その一", "別の会話の目印"):
        _write_transcript(
            project,
            [_entry("assistant", _text(marker)), _entry("assistant", _tool(marker))],
        )
        before = {p.relative_to(project): p.read_bytes() for p in project.rglob("*") if p.is_file()}

        captured = _invoke(hook, project, monkeypatch, capsys)

        _assert_block(hook, captured)
        result = json.loads(captured.out)
        for value in result.values():
            assert marker not in value
        assert {
            p.relative_to(project): p.read_bytes() for p in project.rglob("*") if p.is_file()
        } == before
        outputs.append(result)
    assert outputs[0] == outputs[1]
