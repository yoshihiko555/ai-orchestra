"""codex exec / agy -p の検知ロジックのテスト。

`packages/audit/hooks/audit-cli.py` が実際に使う正規表現パターンを import して
検証する（ローカルにハードコードされたコピーは実装から drift しうるため使わない）。
"""

import pytest

from tests.module_loader import load_module

audit_cli = load_module("audit_cli", "packages/audit/hooks/audit-cli.py")

CODEX_EXEC_RE = audit_cli.CODEX_EXEC_RE
AGY_EXEC_RE = audit_cli.AGY_EXEC_RE


# --- codex exec: 検知すべきケース ---


@pytest.mark.parametrize(
    "command",
    [
        'codex exec --model gpt-5.2-codex --sandbox read-only --full-auto "test" 2>/dev/null',
        "codex exec --model gpt-5.3-codex --sandbox workspace-write --full-auto 'hello'",
        'timeout 5 codex exec --model gpt-5.2-codex --sandbox read-only --full-auto "q"',
        'CODEX_DEBUG=1 codex exec --sandbox read-only --full-auto "debug"',
        'echo done && codex exec --full-auto "chained"',
        'true || codex exec --full-auto "fallback"',
        'pre; codex exec --full-auto "after semicolon"',
        'something | codex exec --full-auto "piped"',
        'codex exec --model gpt-5.5 --sandbox read-only --full-auto "q" < /dev/null 2>/dev/null',
        "codex exec --sandbox read-only 'q' </dev/null 2>/dev/null",
        'true\n./codex exec --full-auto "q"',
        'timeout 30m /usr/local/bin/codex exec --full-auto "q"',
        'timeout 1.5h ./codex exec --full-auto "q"',
        'timeout 90s ./codex exec --full-auto "q"',
        'timeout 2d ./codex exec --full-auto "q"',
    ],
    ids=[
        "basic_codex_exec",
        "workspace_write",
        "timeout_prefix",
        "env_var_prefix",
        "chained_with_and",
        "chained_with_or",
        "after_semicolon",
        "piped",
        "stdin_redirect",
        "stdin_redirect_nospace",
        "new_line_relative_path",
        "minutes_absolute_path",
        "fractional_hours",
        "seconds",
        "days",
    ],
)
def test_codex_detected(command: str) -> None:
    assert CODEX_EXEC_RE.search(command), f"Should detect codex exec: {command}"


# --- codex: 検知してはいけないケース ---


@pytest.mark.parametrize(
    "command",
    [
        "ls -la ~/.codex/",
        "cat /opt/homebrew/bin/codex",
        "codex --version",
        "codex --help",
        "echo codex is great",
        "pip install codex-cli",
        "which codex",
        "file $(which codex)",
        'grep "codex" config.yaml',
        'echo ./codex exec "q"',
        './not-codex exec "q"',
        'CODEX=/usr/local/bin/codex exec "q"',
        'timeout 30x ./codex exec "q"',
        './codex exec-other "q"',
    ],
    ids=[
        "ls_codex_dir",
        "cat_codex_binary",
        "codex_version",
        "codex_help",
        "echo_codex",
        "pip_install",
        "which_codex",
        "file_which_codex",
        "grep_codex",
        "executable_path_as_argument",
        "different_basename",
        "assignment_with_executable_path",
        "invalid_timeout_unit",
        "different_subcommand",
    ],
)
def test_codex_not_detected(command: str) -> None:
    assert not CODEX_EXEC_RE.search(command), f"Should NOT detect codex exec: {command}"


# --- agy -p / --print / --prompt: 検知すべきケース（EV-05） ---


@pytest.mark.parametrize(
    "command",
    [
        'agy -p "research query" 2>/dev/null',
        "agy -p 'What is 1+1?'",
        'agy -p "x" --model gemini-4-neon-high --print-timeout 900s < /dev/null 2>/dev/null',
        "agy -p \"$(cat '/tmp/codex-prompt.abc')\" --output-format stream-json",
        'agy --print "long form flag"',
        'agy --prompt "alias flag"',
        'AGY_X=1 agy -p "env prefix"',
        'timeout 5 agy -p "timeout prefix"',
        'echo done && agy -p "chained"',
        'true; agy -p "after semicolon"',
        'true\n/usr/local/bin/agy --prompt="hello world"',
        "timeout 30m ./agy --prompt=hello",
        "timeout 1.5h ./agy --print=hello",
        "timeout 90s ./agy --print=hello",
        "timeout 2d ./agy --print=hello",
    ],
)
def test_agy_detected(command: str) -> None:
    assert AGY_EXEC_RE.search(command), f"Should detect agy -p: {command}"


# --- agy: 検知してはいけないケース（agy models 等・gemini） ---


@pytest.mark.parametrize(
    "command",
    [
        "agy models",
        "agy --version",
        "agy --help",
        "agy update",
        'agy --prompt-interactive "interactive session"',
        "echo agy is great",
        "which agy",
        'grep "agy" config.yaml',
        'gemini -p "legacy gemini is not detected"',
        "gemini -m gemini-2.5-pro -p 'x'",
        "/usr/local/bin/agy models",
        "./agy models --prompt=hello",
        "./agy -- --prompt=hello",
        "./agy --help; echo --prompt=hello",
        'agy --model "text --prompt=hello"',
        "echo ./agy --print=hello",
        "./not-agy --print=hello",
        "AGY=/usr/local/bin/agy --print=hello",
        "timeout 30x ./agy --print=hello",
    ],
)
def test_agy_not_detected(command: str) -> None:
    assert not AGY_EXEC_RE.search(command), f"Should NOT detect agy -p: {command}"


@pytest.mark.parametrize(
    ("command", "detects_codex", "detects_agy"),
    [
        ('# don\'t forget\nagy -p "x"', False, True),
        ('# don\'t\ncodex exec "hi"', True, False),
        ("echo 'a # b'; agy -p \"x\"", False, True),
        ('x=a#b; agy -p "y"', False, True),
        ('# ignored; agy -p "x"', False, False),
        ('echo ignored; # don\'t; codex exec "hi"', False, False),
        ('# example: cat <<EOF\nagy -p "x"', False, True),
        ('echo \\# ignored; agy -p "x"', False, True),
    ],
)
def test_shell_comments_are_ignored_only_at_word_start(
    command: str, detects_codex: bool, detects_agy: bool
) -> None:
    detection = audit_cli._detection_command(command)
    assert bool(CODEX_EXEC_RE.search(detection)) is detects_codex
    assert bool(AGY_EXEC_RE.search(detection)) is detects_agy


def test_codex_takes_priority_over_agy() -> None:
    """codex exec のプロンプトに agy -p が含まれていても、検知は codex。"""
    command = 'codex exec --full-auto "compare with agy -p approach"'
    detection = audit_cli._detection_command(command)
    assert CODEX_EXEC_RE.search(detection)
