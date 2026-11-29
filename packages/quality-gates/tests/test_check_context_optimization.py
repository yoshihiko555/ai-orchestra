from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from hashlib import sha256
from io import StringIO
from pathlib import Path

import pytest

from tests.module_loader import load_module

check_context_optimization = load_module(
    "check_context_optimization",
    "packages/quality-gates/hooks/check-context-optimization.py",
)


def _settings(**overrides) -> dict:
    base = {"enabled": True, "read_line_threshold": 200, "max_file_size_bytes": 5_242_880}
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# is_enabled
# ---------------------------------------------------------------------------


def test_safe_int_valid() -> None:
    assert check_context_optimization._safe_int(200, 100) == 200


def test_safe_int_invalid_falls_back() -> None:
    assert check_context_optimization._safe_int("bad", 100) == 100
    assert check_context_optimization._safe_int(None, 100) == 100


def test_safe_int_below_minimum_falls_back() -> None:
    assert check_context_optimization._safe_int(0, 100) == 100
    assert check_context_optimization._safe_int(-5, 100) == 100


# ---------------------------------------------------------------------------
# is_enabled
# ---------------------------------------------------------------------------


def test_is_enabled_default_true_when_missing() -> None:
    assert check_context_optimization.is_enabled({}) is True


def test_is_enabled_explicit_false() -> None:
    assert check_context_optimization.is_enabled({"enabled": False}) is False


# ---------------------------------------------------------------------------
# check_read
# ---------------------------------------------------------------------------


def test_check_read_returns_empty_when_file_missing(tmp_path: Path) -> None:
    msg = check_context_optimization.check_read(
        {"file_path": str(tmp_path / "missing.txt")}, _settings()
    )
    assert msg == ""


def test_check_read_returns_empty_when_offset_only(tmp_path: Path) -> None:
    target = tmp_path / "big.txt"
    target.write_text("\n".join(str(i) for i in range(500)))
    msg = check_context_optimization.check_read(
        {"file_path": str(target), "offset": 1}, _settings()
    )
    assert msg == ""


def test_check_read_returns_empty_when_limit_only(tmp_path: Path) -> None:
    target = tmp_path / "big.txt"
    target.write_text("\n".join(str(i) for i in range(500)))
    msg = check_context_optimization.check_read(
        {"file_path": str(target), "limit": 50}, _settings()
    )
    assert msg == ""


def test_check_read_returns_empty_for_small_file(tmp_path: Path) -> None:
    target = tmp_path / "small.txt"
    target.write_text("\n".join(str(i) for i in range(50)))
    msg = check_context_optimization.check_read({"file_path": str(target)}, _settings())
    assert msg == ""


def test_check_read_suggests_for_large_file(tmp_path: Path) -> None:
    target = tmp_path / "large.txt"
    target.write_text("\n".join(str(i) for i in range(500)))
    msg = check_context_optimization.check_read({"file_path": str(target)}, _settings())
    assert "[Context Optimization]" in msg
    assert "offset/limit" in msg
    assert "500 行" in msg


def test_check_read_skipped_when_file_too_large(tmp_path: Path) -> None:
    target = tmp_path / "huge.txt"
    target.write_text("\n".join(str(i) for i in range(500)))
    msg = check_context_optimization.check_read(
        {"file_path": str(target)},
        _settings(max_file_size_bytes=10),
    )
    assert msg == ""


def test_check_read_skipped_for_non_regular_file(tmp_path: Path) -> None:
    fifo = tmp_path / "fifo"
    try:
        os.mkfifo(fifo)
    except (AttributeError, OSError) as exc:
        pytest.skip(f"mkfifo not supported on this platform: {exc}")
    msg = check_context_optimization.check_read({"file_path": str(fifo)}, _settings())
    assert msg == ""


# ---------------------------------------------------------------------------
# check_grep
# ---------------------------------------------------------------------------


def test_check_grep_skipped_for_files_with_matches() -> None:
    msg = check_context_optimization.check_grep(
        {"output_mode": "files_with_matches", "pattern": "foo"}, _settings()
    )
    assert msg == ""


def test_check_grep_skipped_when_head_limit_set() -> None:
    msg = check_context_optimization.check_grep(
        {"output_mode": "content", "pattern": "foo", "head_limit": 30}, _settings()
    )
    assert msg == ""


def test_check_grep_suggests_for_unbounded_content_mode() -> None:
    msg = check_context_optimization.check_grep(
        {"output_mode": "content", "pattern": "foo"}, _settings()
    )
    assert "[Context Optimization]" in msg
    assert "head_limit" in msg
    assert "count" in msg


def test_check_grep_truncates_long_pattern() -> None:
    long_pattern = "x" * 200
    msg = check_context_optimization.check_grep(
        {"output_mode": "content", "pattern": long_pattern}, _settings()
    )
    assert "..." in msg
    assert long_pattern not in msg


# ---------------------------------------------------------------------------
# check_bash
# ---------------------------------------------------------------------------


def test_check_bash_suggests_read_for_cat() -> None:
    msg = check_context_optimization.check_bash({"command": "cat src/foo.py"}, _settings())
    assert "Read" in msg
    assert "cat" in msg
    assert "代わりに Read を使うと出力サイズを制御できます。" in msg
    assert "専用の" not in msg


@pytest.mark.parametrize(
    ("command", "replacement"),
    [
        ("head -n 10 src/foo.py", "Read (offset/limit 指定)"),
        ("tail -n 10 src/foo.py", "Read (末尾は offset で指定)"),
    ],
)
def test_check_bash_read_advice_remains_unconditional(command: str, replacement: str) -> None:
    msg = check_context_optimization.check_bash({"command": command}, _settings())
    assert f"代わりに {replacement} を使うと出力サイズを制御できます。" in msg
    assert "専用の" not in msg


def test_check_bash_suggests_glob_for_find() -> None:
    msg = check_context_optimization.check_bash({"command": "find . -name '*.py'"}, _settings())
    assert "Glob" in msg
    assert "専用の Glob ツール" in msg
    assert "head -n" in msg


def test_check_bash_suggests_grep_for_rg_search() -> None:
    msg = check_context_optimization.check_bash({"command": "rg foo src/"}, _settings())
    assert "Grep" in msg
    assert "専用の Grep ツール" in msg
    assert "-c" in msg
    assert "-l" in msg
    assert "head -n" in msg


def test_check_bash_rg_files_suggests_glob_not_grep_style() -> None:
    """`rg --files` はファイル列挙モードなので、`-c`/`-l`（検索向け）ではなく
    Glob/head/wc の専用案内が出ることを確認する（Issue #463 レビュー指摘: `-c`/`-l`
    を付けると `rg --files -c path` のように `path` が検索パターン扱いになり誤動作する）。
    """
    msg = check_context_optimization.check_bash({"command": "rg --files src/"}, _settings())
    assert "Glob" in msg
    assert "`-c`" not in msg
    assert "`-l`" not in msg
    assert "head -n" in msg


def test_check_bash_rg_files_with_wrapper_prefix_suggests_glob() -> None:
    """`sudo rg --files` のようにラッパーが付いていても `--files` 専用案内になることを確認する。"""
    msg = check_context_optimization.check_bash({"command": "sudo rg --files src/"}, _settings())
    assert "Glob" in msg
    assert "`-c`" not in msg
    assert "`-l`" not in msg
    assert "head -n" in msg


def test_check_bash_grep_advice_does_not_require_grep_tool() -> None:
    msg = check_context_optimization.check_bash({"command": "grep TODO src/app.py"}, _settings())
    assert "専用の Grep ツールがあれば" in msg
    assert "無ければ Bash の grep のまま" in msg
    assert "-c" in msg
    assert "-l" in msg
    assert "head -n" in msg
    assert "代わりに Grep" not in msg


def test_check_bash_find_advice_does_not_require_glob_tool() -> None:
    msg = check_context_optimization.check_bash({"command": "find . -name '*.py'"}, _settings())
    assert "専用の Glob ツールがあれば" in msg
    assert "無ければ Bash の find のまま" in msg
    assert "-maxdepth" in msg
    assert "head -n" in msg
    assert "代わりに Glob" not in msg


def test_check_bash_handles_sudo_prefix() -> None:
    msg = check_context_optimization.check_bash({"command": "sudo cat /etc/hosts"}, _settings())
    assert "Read" in msg


def test_check_bash_handles_chained_wrapper_prefixes() -> None:
    msg = check_context_optimization.check_bash(
        {"command": "sudo nice cat /etc/hosts"}, _settings()
    )
    assert "Read" in msg


def test_check_bash_returns_empty_when_only_wrappers() -> None:
    msg = check_context_optimization.check_bash({"command": "sudo nice"}, _settings())
    assert msg == ""


def test_check_bash_returns_empty_for_unknown_command() -> None:
    msg = check_context_optimization.check_bash({"command": "git status"}, _settings())
    assert msg == ""


def test_check_bash_returns_empty_for_invalid_shell_syntax() -> None:
    msg = check_context_optimization.check_bash({"command": "cat 'unterminated"}, _settings())
    assert msg == ""


def test_check_bash_returns_empty_for_blank_command() -> None:
    msg = check_context_optimization.check_bash({"command": ""}, _settings())
    assert msg == ""


# ---------------------------------------------------------------------------
# _sanitize_for_message
# ---------------------------------------------------------------------------


def test_sanitize_strips_control_characters() -> None:
    result = check_context_optimization._sanitize_for_message("foo\nbar\rbaz\x00qux")
    assert "\n" not in result
    assert "\r" not in result
    assert "\x00" not in result
    assert "foo" in result and "qux" in result


def test_sanitize_truncates_long_strings() -> None:
    result = check_context_optimization._sanitize_for_message("x" * 500, max_len=20)
    assert len(result) == 20
    assert result.endswith("...")


def test_check_grep_sanitizes_pattern_with_newline() -> None:
    msg = check_context_optimization.check_grep(
        {"output_mode": "content", "pattern": "foo\nbar"},
        _settings(),
    )
    pattern_line_count = sum(1 for line in msg.split("\n") if "pattern:" in line)
    assert pattern_line_count == 1
    assert "foo bar" in msg or "'foo bar'" in msg


# ---------------------------------------------------------------------------
# main(): EV-17 (stdin/stdout contract), EV-10 (fail-open)
# ---------------------------------------------------------------------------


def _make_stdin(payload: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", StringIO(json.dumps(payload)))


@pytest.fixture
def run_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Callable[..., str]:
    monkeypatch.chdir(tmp_path)

    def invoke(tool_name: str, tool_input: dict, **context: object) -> str:
        _make_stdin(
            {"cwd": str(tmp_path), "tool_name": tool_name, "tool_input": tool_input, **context},
            monkeypatch,
        )
        with pytest.raises(SystemExit) as exc_info:
            check_context_optimization.main()

        assert exc_info.value.code == 0
        stdout = capsys.readouterr().out
        if not stdout:
            return ""
        return json.loads(stdout)["hookSpecificOutput"]["additionalContext"]

    return invoke


@pytest.mark.parametrize(
    "command",
    [
        "grep -c x f",
        "grep -l x f",
        "grep -rl x .",
        "grep -nc x f",
        "grep -lc x f",
        "grep -rli foo .",
        "grep -cA1 foo .",
        "grep --count x f",
        "grep --files-with-matches x f",
        "rg -l x .",
        "rg -lg '*.lua' foo",
        "rg --files | head -n 20",
        "rg --files | wc -l",
        "rg --files | wc -l>out",
        "find . -maxdepth 2 -name '*.py'",
        "find -- . -maxdepth 2",
        "find . | sort | wc -l",
        "grep x f | sort | head -n 5",
        "grep x f|head",
        "grep x f|head>out",
        "grep x f |\n head",
        "\ngrep -c foo f",
        "\n\n grep x f |\n\n head",
        "grep -r foo $(ls | head -3) | wc -l",
        "grep -r foo .#x | head",
        r"grep -r foo .\ #x | head",
        "sudo time nice grep -l x f",
    ],
)
def test_main_skips_narrowed_bash_search_without_claiming_marker(
    run_hook: Callable[..., str], tmp_path: Path, command: str
) -> None:
    assert run_hook("Bash", {"command": command}, session_id="narrowed-bash") == ""
    assert not (tmp_path / ".claude" / "state").exists()


@pytest.mark.parametrize(
    "command",
    [
        "grep -n x f",
        "grep -C 1 x f",
        "grep -L x f",
        "grep -- -l f",
        "grep -rn -e -c .",
        "rg -tcpp foo .",
        "rg -tc foo",
        "rg -ntcpp foo",
        "rg -g '*.lua' foo",
        "rg --files",
        "find . -name '*.py'",
        "grep x f; head g",
        "grep x f&&ls|head",
        "grep x f||ls|head",
        "grep x f | sort; head g",
        "grep x f | wc -c",
        "grep x f | sort -l",
        "grep '|' head",
        r"grep \| head",
        "grep -r foo $(ls | head -3)",
        "grep -r foo $( (ls | head -3) )",
        "grep -r foo $(ls -c .)",
        "grep -r foo `ls | head -1`",
        "grep -r foo `ls -l .`",
        "grep -r foo . #x | head",
        "grep -r foo . # ' | head",
        "cat f | head",
    ],
)
def test_main_emits_bash_notice_without_applicable_narrowing(
    run_hook: Callable[..., str], command: str
) -> None:
    assert "[Context Optimization] Bash" in run_hook("Bash", {"command": command})


def test_main_bash_notice_is_once_per_session_and_command_kind(
    run_hook: Callable[..., str],
) -> None:
    for command in ("grep x f", "find .", "rg x .", "rg --files", "cat f", "head f", "tail f"):
        assert run_hook("Bash", {"command": command}, session_id="one-session")
        assert run_hook("Bash", {"command": command}, session_id="one-session") == ""
    assert run_hook("Bash", {"command": "grep y g"}, session_id="one-session") == ""
    assert run_hook("Bash", {"command": "grep x f"}, session_id="another-session")


@pytest.mark.parametrize("agent_id", ["child", "main"])
def test_main_bash_notice_is_once_in_main_and_each_agent_context(
    run_hook: Callable[..., str], agent_id: str
) -> None:
    tool_input = {"command": "grep x f", "agent_id": "child"}
    for context in ({}, {"agent_id": agent_id}, {"agent_id": "other-child"}):
        assert run_hook("Bash", tool_input, session_id="shared-session", **context)
        assert run_hook("Bash", tool_input, session_id="shared-session", **context) == ""


@pytest.mark.parametrize("agent_id", ["", " ", " \t\n", None, 42])
def test_main_bash_notice_shares_main_context_without_usable_agent_id(
    run_hook: Callable[..., str], agent_id: object
) -> None:
    tool_input = {"command": "grep x f", "agent_id": "child"}
    assert run_hook("Bash", tool_input, session_id="shared-session")
    assert run_hook("Bash", tool_input, session_id="shared-session", agent_id=agent_id) == ""


@pytest.mark.parametrize(
    "context", [{}, {"session_id": ""}, {"session_id": None}, {"session_id": 42}]
)
def test_main_without_session_repeats_notice_without_state(
    run_hook: Callable[..., str], tmp_path: Path, context: dict
) -> None:
    for _ in range(2):
        assert run_hook("Bash", {"command": "grep x f"}, **context)
    assert not (tmp_path / ".claude" / "state").exists()


def test_main_suppresses_notice_when_marker_cannot_be_written(
    run_hook: Callable[..., str], tmp_path: Path
) -> None:
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    (claude_dir / "state").write_text("状態ディレクトリを作れない")

    assert run_hook("Bash", {"command": "grep x f"}, session_id="blocked-session") == ""


def test_main_stores_only_an_empty_hashed_marker_in_the_project_root(
    run_hook: Callable[..., str], tmp_path: Path
) -> None:
    (tmp_path / ".claude").mkdir()
    subdirectory = tmp_path / "subdirectory"
    subdirectory.mkdir()
    session_id = "private/session-id"

    assert run_hook(
        "Bash",
        {"command": "grep private-pattern private-file"},
        cwd=str(subdirectory),
        session_id=session_id,
        agent_id="private-agent",
    )

    suggestions = tmp_path / ".claude" / "state" / "suggestions"
    [session] = suggestions.iterdir()
    assert session.name == sha256(session_id.encode()).hexdigest()
    [marker] = session.iterdir()
    assert re.fullmatch(r"[0-9a-f]{64}", marker.name)
    assert marker.read_bytes() == b""
    assert not (subdirectory / ".claude").exists()


def test_main_read_notice_is_once_per_session_and_independent_of_bash(
    run_hook: Callable[..., str], tmp_path: Path
) -> None:
    target = tmp_path / "large.txt"
    target.write_text("行\n" * 201)
    tool_input = {"file_path": str(target)}
    session_id = "read-session"

    assert run_hook("Read", {**tool_input, "limit": 1}, session_id=session_id) == ""
    assert "201 行" in run_hook("Read", tool_input, session_id=session_id)
    assert run_hook("Read", tool_input, session_id=session_id) == ""
    assert run_hook("Bash", {"command": "grep x f"}, session_id=session_id)


def test_main_grep_tool_notice_repeats_without_creating_state(
    run_hook: Callable[..., str], tmp_path: Path
) -> None:
    for _ in range(2):
        assert run_hook(
            "Grep", {"output_mode": "content", "pattern": "x"}, session_id="grep-tool-session"
        )
    assert not (tmp_path / ".claude" / "state").exists()


def test_main_outputs_suggestion_for_large_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """EV-17: 提案があるときのみ additionalContext を出力する。"""
    target = tmp_path / "large.txt"
    target.write_text("\n".join(str(i) for i in range(500)))
    _make_stdin(
        {
            "cwd": str(tmp_path),
            "tool_name": "Read",
            "tool_input": {"file_path": str(target)},
        },
        monkeypatch,
    )

    with pytest.raises(SystemExit) as exc_info:
        check_context_optimization.main()

    assert exc_info.value.code == 0
    output = json.loads(capsys.readouterr().out)
    context = output["hookSpecificOutput"]["additionalContext"]
    assert "[Context Optimization]" in context


def test_main_outputs_nothing_when_no_suggestion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """EV-17: 提案が無い場合は標準出力しない。"""
    target = tmp_path / "small.txt"
    target.write_text("\n".join(str(i) for i in range(10)))
    _make_stdin(
        {
            "cwd": str(tmp_path),
            "tool_name": "Read",
            "tool_input": {"file_path": str(target)},
        },
        monkeypatch,
    )

    with pytest.raises(SystemExit) as exc_info:
        check_context_optimization.main()

    assert exc_info.value.code == 0
    assert capsys.readouterr().out == ""


def test_main_no_op_when_context_optimization_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "large.txt"
    target.write_text("\n".join(str(i) for i in range(500)))
    monkeypatch.setattr(
        check_context_optimization,
        "_load_settings",
        lambda _project_dir: {"enabled": False},
    )
    _make_stdin(
        {
            "cwd": str(tmp_path),
            "tool_name": "Read",
            "tool_input": {"file_path": str(target)},
        },
        monkeypatch,
    )

    with pytest.raises(SystemExit) as exc_info:
        check_context_optimization.main()

    assert exc_info.value.code == 0
    assert capsys.readouterr().out == ""


def test_main_no_op_when_quality_gate_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """EV-21: quality_gate.enabled=false のときは context_optimization.enabled
    に関わらず提案を含む全動作を行わないことを確認する。"""
    target = tmp_path / "large.txt"
    target.write_text("\n".join(str(i) for i in range(500)))
    monkeypatch.setattr(
        check_context_optimization,
        "_load_quality_gate_settings",
        lambda _project_dir: {"enabled": False},
    )
    called = {"ran": False}

    def _fail_if_called(_project_dir):  # type: ignore[no-untyped-def]
        called["ran"] = True
        return {"enabled": True}

    monkeypatch.setattr(check_context_optimization, "_load_settings", _fail_if_called)
    _make_stdin(
        {
            "cwd": str(tmp_path),
            "tool_name": "Read",
            "tool_input": {"file_path": str(target)},
        },
        monkeypatch,
    )

    with pytest.raises(SystemExit) as exc_info:
        check_context_optimization.main()

    assert exc_info.value.code == 0
    assert called["ran"] is False
    assert capsys.readouterr().out == ""


def test_main_normalizes_subdirectory_before_config_lookups(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """両方の feature 設定を subdirectory ではなく project root から読む。"""
    repo_root = tmp_path / "repo"
    (repo_root / ".claude").mkdir(parents=True)
    subdirectory = repo_root / "packages" / "sub"
    subdirectory.mkdir(parents=True)
    config_calls = []

    def _load_config(project_dir: str) -> dict:
        config_calls.append(project_dir)
        return {
            "features": {
                "quality_gate": {"enabled": True},
                "context_optimization": {"enabled": False},
            }
        }

    monkeypatch.setattr(check_context_optimization, "load_quality_gates_config", _load_config)
    _make_stdin(
        {
            "cwd": str(subdirectory),
            "tool_name": "Bash",
            "tool_input": {"command": "cat src/main.py"},
        },
        monkeypatch,
    )

    with pytest.raises(SystemExit) as exc_info:
        check_context_optimization.main()

    assert exc_info.value.code == 0
    assert config_calls == [str(repo_root), str(repo_root)]
    assert capsys.readouterr().out == ""


def test_main_ignores_invalid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", StringIO("{not valid json"))

    with pytest.raises(SystemExit) as exc_info:
        check_context_optimization.main()

    assert exc_info.value.code == 0


def test_main_fails_open_on_unexpected_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """EV-10: main() 全体を囲む例外捕捉が stderr ログ + exit 0 で fail-open する。"""
    _make_stdin(
        {
            "cwd": str(tmp_path),
            "tool_name": "Read",
            "tool_input": {"file_path": str(tmp_path / "x.txt")},
        },
        monkeypatch,
    )

    def _raise(_project_dir: str) -> dict:
        raise RuntimeError("boom")

    monkeypatch.setattr(check_context_optimization, "_load_settings", _raise)

    with pytest.raises(SystemExit) as exc_info:
        check_context_optimization.main()

    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "boom" in captured.err


# ---------------------------------------------------------------------------
# Issue #134 レビュー指摘: AI_ORCHESTRA_DIR 未設定時の hook_common フォールバック
# ---------------------------------------------------------------------------


def test_hook_runs_without_ai_orchestra_dir_env_var(tmp_path: Path) -> None:
    """post-implementation-review.py と同じフォールバック欠落があったため、
    同じ回帰テストを適用する。AI_ORCHESTRA_DIR 未設定でも hook_common の
    import に失敗せず fail-open（exit 0）で終わることを確認する。"""
    hook_path = (
        Path(__file__).resolve().parents[3]
        / "packages"
        / "quality-gates"
        / "hooks"
        / "check-context-optimization.py"
    )
    payload = {
        "tool_name": "Read",
        "cwd": str(tmp_path),
        "tool_input": {"file_path": str(tmp_path / "x.txt")},
    }
    env = {k: v for k, v in os.environ.items() if k != "AI_ORCHESTRA_DIR"}

    result = subprocess.run(  # noqa: S603
        [sys.executable, str(hook_path)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=str(tmp_path),
        env=env,
        timeout=30,
    )

    assert result.returncode == 0
    assert "ModuleNotFoundError" not in result.stderr
