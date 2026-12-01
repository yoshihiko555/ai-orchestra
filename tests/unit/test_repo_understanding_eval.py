"""リポジトリ把握の評価を、実 API を呼ばずに検証する。"""

from __future__ import annotations

import itertools
import json
import socket
import subprocess
import tarfile
from collections import Counter
from io import BytesIO
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest
import yaml

from tests.module_loader import REPO_ROOT, load_module
from tests.unit.test_llm_cli import isolated_environment as isolated_environment

CATEGORIES = ("location", "flow", "configuration", "cross_file")
QUESTIONS = REPO_ROOT / "docs/evaluation/repo-understanding/questions.yaml"


@pytest.fixture(autouse=True)
def no_external_execution(monkeypatch):
    reject = Mock(side_effect=AssertionError("実 CLI・実 API の実行は禁止です。"))

    def git_listing(argv, **kwargs):
        # 根拠確認は実物を通し、Git による許可一覧だけを外部境界で置き換える。
        assert "agy" not in argv
        assert argv[:2] == ["git", "-C"] and argv[3] == "ls-files"
        assert "--exclude-standard" in argv and "-z" in argv
        assert (Path(argv[2]) / "src/config.py").is_file()
        assert kwargs["check"] is True and kwargs["timeout"] > 0
        listing = b"" if "--ignored" in argv else b"src/config.py\0"
        return subprocess.CompletedProcess(argv, 0, stdout=listing, stderr=b"")

    monkeypatch.setattr(subprocess, "run", git_listing)
    monkeypatch.setattr(subprocess, "Popen", reject)
    monkeypatch.setattr(socket.socket, "connect", reject)


@pytest.fixture
def evaluator():
    return load_module("repo_understanding_eval", "tests/experiments/repo_understanding_eval.py")


def _question(qid="L-01", category="location"):
    return {
        "id": qid,
        "category": category,
        "question": f"{qid}: 設定を読む関数はどこですか？",
        "expected_points": ["load_config が設定を読む"],
        "evidence": [
            {
                "path": "src/config.py",
                "start_line": 2,
                "end_line": 3,
                "contains": "def load_config():",
            }
        ],
    }


def _citation(start=2, end=3, **extra):
    return {
        "path": "src/config.py",
        "start_line": start,
        "end_line": end,
        "claim": "設定を読む関数",
        **extra,
    }


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / "src").mkdir(parents=True)
    (root / ".git").touch()
    (root / "src/config.py").write_text(
        "# 設定\ndef load_config():\n    return {}\n# 終わり\n", encoding="utf-8"
    )
    return root


def _write_questions(tmp_path, questions):
    path = tmp_path / "questions.yaml"
    path.write_text(yaml.safe_dump({"questions": questions}, allow_unicode=True), encoding="utf-8")
    return path


def _main(evaluator, argv, **kwargs):
    try:
        return evaluator.main([str(arg) for arg in argv], **kwargs)
    except SystemExit as exc:
        return exc.code


def _run_args(
    path: Path,
    project: Path,
    output: Path,
    *,
    confirm: bool = True,
    profile: str | None = "read-profile",
    methods: str | None = None,
) -> list[str | Path]:
    args = [
        "run",
        "--questions",
        path,
        "--project",
        project,
        "--out",
        output,
    ]
    if profile is not None:
        args.extend(["--profile", profile])
    if methods is not None:
        args.extend(["--methods", methods])
    if confirm:
        args.append("--confirm-real-api")
    return args


def _agent_result(**extra):
    return {
        "status": "complete",
        "stop_reason": None,
        "turns": 2,
        "tokens": {"input": 11, "output": 3, "total": 14},
        "answer": "対象方式の回答",
        "citations": [_citation(verified=True)],
        "files_read": ["src/config.py"],
        "unverified_count": 0,
        **extra,
    }


def _baseline_stream(project):
    events = [
        {
            "type": "assistant",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "read-1",
                        "name": "Read",
                        "input": {
                            "file_path": str(project / "src/config.py"),
                            "offset": 2,
                            "limit": 2,
                        },
                    }
                ],
            },
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "read-1",
                        "content": "2→def load_config():\n3→    return {}",
                        "is_error": False,
                    }
                ]
            },
        },
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": json.dumps(
                {
                    "answer": "基準方式の回答",
                    "citations": [_citation(), _citation(4, 4)],
                },
                ensure_ascii=False,
            ),
            "usage": {
                "input_tokens": 5,
                "cache_creation_input_tokens": 7,
                "cache_read_input_tokens": 11,
                "output_tokens": 3,
            },
        },
    ]
    return "\n".join(json.dumps(event, ensure_ascii=False) for event in events)


class EvaluationRunner:
    """runner の戻り値と agent のファイル出力だけを置き換える。"""

    def __init__(
        self,
        project: Path,
        *,
        agent_result: dict | None = None,
        agent_code: int = 0,
        broken: str | None = None,
        grade_correct: bool = True,
        profile: str = "read-profile",
    ) -> None:
        self.project = project
        self.agent_result = _agent_result() if agent_result is None else agent_result
        self.agent_code = agent_code
        self.broken = broken
        self.grade_correct = grade_correct
        self.profile = profile
        self.calls = []
        self.agent_outputs = []
        self.grade_prompts = []

    def __call__(self, argv, cwd, timeout):
        argv = [str(arg) for arg in argv]
        assert "agy" not in argv
        assert Path(cwd) == self.project
        assert timeout > 0
        self.calls.append(argv)
        if "agent" in argv:
            assert argv[argv.index("agent") - 1] == "llm"
            assert f"--profile={self.profile}" in argv
            assert Path(argv[argv.index("--project") + 1]) == self.project
            output = Path(cwd) / Path(argv[argv.index("--output") + 1])
            assert not output.exists() or not any(output.iterdir())
            output.mkdir(parents=True, exist_ok=True)
            self.agent_outputs.append(output)
            if self.broken != "missing":
                text = "{" if self.broken == "invalid" else json.dumps(self.agent_result)
                (output / "result.json").write_text(text, encoding="utf-8")
            (output / "exit").write_text(f"{self.agent_code}\n", encoding="utf-8")
            return self.agent_code, ""
        assert "-p" in argv
        assert "--" in argv
        assert json.loads(argv[argv.index("--settings") + 1])["disableAllHooks"] is True
        assert "--strict-mcp-config" in argv
        assert "--no-session-persistence" in argv
        tools = argv[argv.index("--tools") + 1]
        if tools:
            assert set(tools.split(",")) == {"Read", "Grep", "Glob"}
            assert argv[argv.index("--output-format") + 1] == "stream-json"
            assert "--verbose" in argv
            return 0, _baseline_stream(self.project)
        assert argv[argv.index("--output-format") + 1] == "json"
        schema = json.loads(argv[argv.index("--json-schema") + 1])
        assert "correct" in schema["properties"]
        prompt = argv[argv.index("--") + 1]
        self.grade_prompts.append(json.loads(prompt.split("\n", 1)[1]))
        return 0, json.dumps(
            {"structured_output": {"correct": self.grade_correct, "reason": "要点との照合結果"}}
        )


def _run(evaluator, tmp_path, project, questions=None, **runner_options):
    questions = [_question()] if questions is None else questions
    path = _write_questions(tmp_path, questions)
    output = tmp_path / "run"
    runner = EvaluationRunner(project, **runner_options)
    ticks = itertools.count()
    code = _main(
        evaluator, _run_args(path, project, output), runner=runner, clock=lambda: float(next(ticks))
    )
    assert code == 0
    return json.loads((output / "results.json").read_text(encoding="utf-8")), output, runner


def _record(
    method,
    qid="L-01",
    category="location",
    correct=True,
    verified=(True,),
    input_tokens=2,
    output_tokens=1,
    elapsed=1,
):
    return {
        "question_id": qid,
        "category": category,
        "method": method,
        "correct": correct,
        "citations": [_citation(verified=value) for value in verified],
        "tokens": {
            "input": input_tokens,
            "output": output_tokens,
            "total": input_tokens + output_tokens,
        },
        "elapsed_sec": elapsed,
    }


def test_shipped_questions_have_balanced_categories_and_verified_source_anchors():
    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    assert len(questions) == len({question["id"] for question in questions}) == 20
    assert Counter(question["category"] for question in questions) == dict.fromkeys(CATEGORIES, 5)
    for question in questions:
        assert isinstance(question["question"], str) and question["question"].strip()
        assert question["expected_points"]
        assert all(
            isinstance(point, str) and point.strip() for point in question["expected_points"]
        )
        assert question["evidence"]
        for evidence in question["evidence"]:
            path = REPO_ROOT / evidence["path"]
            assert path.resolve().is_relative_to(REPO_ROOT.resolve())
            lines = path.read_text(encoding="utf-8").splitlines()
            start, end = evidence["start_line"], evidence["end_line"]
            assert type(start) is int and type(end) is int
            assert 1 <= start <= end <= len(lines)
            assert isinstance(evidence["contains"], str) and evidence["contains"]
            assert evidence["contains"] in "\n".join(lines[start - 1 : end])


def test_check_accepts_current_anchors_without_external_execution(evaluator, tmp_path, project):
    path = _write_questions(tmp_path, [_question()])
    assert _main(evaluator, ["check", "--questions", path, "--project", project]) == 0


def test_check_rejects_shifted_anchor_even_when_text_still_exists(evaluator, tmp_path, project):
    path = _write_questions(tmp_path, [_question()])
    source = project / "src/config.py"
    source.write_text("# 追加行\n# 追加行\n" + source.read_text(encoding="utf-8"), encoding="utf-8")
    assert _main(evaluator, ["check", "--questions", path, "--project", project]) != 0


@pytest.mark.parametrize(
    "invalid",
    ["duplicate", "missing_points", "missing_evidence", "missing_anchor", "invalid_range"],
)
def test_check_rejects_incomplete_question_contract(evaluator, tmp_path, project, invalid):
    question = _question()
    questions = [question]
    if invalid == "duplicate":
        questions.append(_question())
    elif invalid == "missing_points":
        question["expected_points"] = []
    elif invalid == "missing_evidence":
        question["evidence"] = []
    elif invalid == "missing_anchor":
        question["evidence"][0].pop("contains")
    else:
        question["evidence"][0]["end_line"] = 1
    path = _write_questions(tmp_path, questions)
    assert _main(evaluator, ["check", "--questions", path, "--project", project]) != 0


def test_run_requires_confirmation_before_any_runner_call(evaluator, tmp_path, project):
    path = _write_questions(tmp_path, [_question()])
    runner = Mock(side_effect=AssertionError("了承前に実行してはいけません。"))
    code = _main(
        evaluator, _run_args(path, project, tmp_path / "run", confirm=False), runner=runner
    )
    assert code != 0
    runner.assert_not_called()


def test_run_uses_same_questions_and_fresh_agent_output_directories(evaluator, tmp_path, project):
    questions = [_question(), _question("F-02", "flow")]
    results, output, runner = _run(evaluator, tmp_path, project, questions)
    assert runner.agent_outputs == [output / "agent/L-01", output / "agent/F-02"]
    records = results["records"]
    assert Counter((item["question_id"], item["method"]) for item in records) == {
        (question["id"], method): 1 for question in questions for method in ("baseline", "agent")
    }
    for question in questions:
        exploration = [
            args
            for args in runner.calls
            if question["question"] in args[-1] and "--json-schema" not in args
        ]
        assert len(exploration) == 2


def test_run_reads_relative_output_from_launch_directory_with_different_project(
    evaluator, tmp_path, project, monkeypatch
):
    path = _write_questions(tmp_path, [_question()])
    launch_dir = tmp_path / "launch"
    launch_dir.mkdir()
    monkeypatch.chdir(launch_dir)
    runner = EvaluationRunner(project)

    assert _main(evaluator, _run_args(path, project, Path("run")), runner=runner) == 0

    output = launch_dir / "run"
    results = json.loads((output / "results.json").read_text(encoding="utf-8"))
    agent = next(record for record in results["records"] if record["method"] == "agent")
    assert agent["error"] is None
    assert agent["answer"] == "対象方式の回答"
    command = next(argv for argv in runner.calls if "agent" in argv)
    assert Path(command[command.index("--output") + 1]) == output / "agent/L-01"
    assert runner.agent_outputs == [output / "agent/L-01"]
    assert not (project / "run").exists()


def test_run_rejects_relative_symlink_output_before_runner_call(
    evaluator, tmp_path, project, monkeypatch
):
    path = _write_questions(tmp_path, [_question()])
    launch_dir = tmp_path / "launch"
    launch_dir.mkdir()
    target = tmp_path / "empty"
    target.mkdir()
    link = launch_dir / "link"
    link.symlink_to(target, target_is_directory=True)
    monkeypatch.chdir(launch_dir)
    runner = Mock(side_effect=AssertionError("symlink の出力先では実行禁止です。"))

    assert _main(evaluator, _run_args(path, project, Path("link")), runner=runner) != 0

    runner.assert_not_called()
    assert link.is_symlink()
    assert list(target.iterdir()) == []


@pytest.mark.parametrize("relative", [False, True])
def test_run_rejects_used_output_without_calls_or_overwriting(
    evaluator, tmp_path, project, monkeypatch, relative
):
    path = _write_questions(tmp_path, [_question()])
    output = tmp_path / "run"
    output.mkdir()
    previous = output / "results.json"
    previous.write_bytes(b"previous results\n")
    monkeypatch.chdir(tmp_path)
    output_arg = Path("run") if relative else output
    runner = Mock(side_effect=AssertionError("使用済み出力先では実行禁止です。"))
    assert _main(evaluator, _run_args(path, project, output_arg), runner=runner) != 0
    runner.assert_not_called()
    assert previous.read_bytes() == b"previous results\n"
    assert list(output.iterdir()) == [previous]


def test_baseline_read_ranges_and_cached_tokens_reach_results(evaluator, tmp_path, project):
    results, _, _ = _run(evaluator, tmp_path, project)
    baseline = next(item for item in results["records"] if item["method"] == "baseline")
    assert [item["verified"] for item in baseline["citations"]] == [True, False]
    assert baseline["tokens"] == {"input": 23, "output": 3, "total": 26}
    assert baseline["elapsed_sec"] > 0


def test_agent_unverified_citations_reach_metrics(evaluator, tmp_path, project):
    results, _, _ = _run(
        evaluator,
        tmp_path,
        project,
        agent_result=_agent_result(
            citations=[_citation(verified=False)],
            unverified_count=1,
        ),
    )
    assert results["summary"]["overall"]["agent"]["unverified_ratio"] == 1


def test_partial_answer_is_graded_and_stop_reason_is_preserved(evaluator, tmp_path, project):
    results, output, _ = _run(
        evaluator,
        tmp_path,
        project,
        agent_code=9,
        agent_result=_agent_result(
            status="partial",
            stop_reason="quota_exhausted",
            turns=4,
        ),
    )
    agent = next(item for item in results["records"] if item["method"] == "agent")
    assert agent["correct"] is True
    assert agent["answer"] == "対象方式の回答"
    assert agent["status"] == "partial"
    assert agent["stop_reason"] == "quota_exhausted"
    assert agent["exit_code"] == 9
    spot_check = (output / "spot-check.md").read_text(encoding="utf-8")
    assert "quota_exhausted" in spot_check and "9" in spot_check


@pytest.mark.parametrize("broken", ["missing", "invalid"])
def test_missing_or_invalid_result_counts_as_incorrect(evaluator, tmp_path, project, broken):
    results, _, _ = _run(evaluator, tmp_path, project, broken=broken, agent_code=8)
    agent = next(item for item in results["records"] if item["method"] == "agent")
    assert agent["correct"] is False
    assert agent["exit_code"] == 8
    assert agent["error"]
    assert results["summary"]["overall"]["agent"]["accuracy"] == 0


@pytest.mark.parametrize("agent_answer", ["対象方式の回答", "対象方式の別の回答"])
def test_grader_compares_expected_points_and_spot_check_contains_both_answers(
    evaluator, tmp_path, project, agent_answer
):
    results, output, runner = _run(
        evaluator, tmp_path, project, agent_result=_agent_result(answer=agent_answer)
    )
    assert len([args for args in runner.calls if "--json-schema" in args]) == 2
    assert [prompt["answer"] for prompt in runner.grade_prompts] == [
        "基準方式の回答",
        agent_answer,
    ]
    assert [prompt["expected_points"] for prompt in runner.grade_prompts] == [
        _question()["expected_points"],
        _question()["expected_points"],
    ]
    assert all(item["correct"] is True for item in results["records"])
    spot_check = (output / "spot-check.md").read_text(encoding="utf-8")
    for value in (
        _question()["question"],
        "load_config が設定を読む",
        "基準方式の回答",
        agent_answer,
        "要点との照合結果",
    ):
        assert value in spot_check


def test_grader_rejection_reaches_record_and_accuracy(evaluator, tmp_path, project):
    results, _, _ = _run(evaluator, tmp_path, project, grade_correct=False)
    assert all(item["correct"] is False for item in results["records"])
    for method in ("baseline", "agent"):
        assert results["summary"]["overall"][method]["accuracy"] == 0


def test_metrics_are_weighted_by_citations_and_grouped_by_category(evaluator):
    records = [
        _record("baseline"),
        _record("agent", verified=(False,), input_tokens=5, output_tokens=2, elapsed=2),
        _record("baseline", "F-02", "flow"),
        _record(
            "agent",
            "F-02",
            "flow",
            correct=False,
            verified=(True,) * 9,
            input_tokens=7,
            output_tokens=4,
            elapsed=3,
        ),
    ]
    summary = evaluator.summarize(records)
    agent = summary["overall"]["agent"]
    assert agent["accuracy"] == 0.5
    assert agent["unverified_ratio"] == 0.1
    assert agent["tokens"] == {"input": 12, "output": 6, "total": 18}
    assert agent["elapsed_sec"] == 5
    assert summary["overall"]["baseline"]["accuracy"] == 1
    assert summary["by_category"]["location"]["agent"]["accuracy"] == 1
    assert summary["by_category"]["location"]["agent"]["unverified_ratio"] == 1
    assert summary["by_category"]["flow"]["agent"]["accuracy"] == 0
    assert summary["by_category"]["flow"]["agent"]["unverified_ratio"] == 0


@pytest.mark.parametrize(
    "baseline_correct,correct,unverified,citations,accepted,accuracy_ok,citations_ok",
    [
        (20, 18, 1, 10, True, True, True),
        (20, 17, 0, 10, False, False, True),
        (20, 18, 2, 19, False, True, False),
        (20, 20, 0, 0, False, True, False),
        (10, 9, 1, 10, True, True, True),
        (10, 8, 1, 10, False, False, True),
    ],
)
def test_adoption_uses_both_thresholds_and_reports_failed_condition(
    evaluator, baseline_correct, correct, unverified, citations, accepted, accuracy_ok, citations_ok
):
    records = []
    flags = (False,) * unverified + (True,) * (citations - unverified)
    for index in range(20):
        qid = f"L-{index + 1:02}"
        records.append(_record("baseline", qid, correct=index < baseline_correct))
        records.append(
            _record("agent", qid, correct=index < correct, verified=flags if index == 0 else ())
        )
    summary = evaluator.summarize(records)
    adoption = summary["adoption"]["agent"]
    assert adoption["accepted"] is accepted
    assert adoption["accuracy_ok"] is accuracy_ok
    assert adoption["citations_ok"] is citations_ok
    if citations == 0:
        assert summary["overall"]["agent"]["unverified_ratio"] is None


def test_report_rebuilds_metrics_and_links_spot_check_without_api(evaluator, tmp_path, project):
    _, output, _ = _run(evaluator, tmp_path, project)
    report_dir = tmp_path / "report"
    runner = Mock(side_effect=AssertionError("保存結果の報告に実 API は不要です。"))
    assert (
        _main(
            evaluator,
            ["report", "--results", output / "results.json", "--out", report_dir],
            runner=runner,
        )
        == 0
    )
    runner.assert_not_called()
    draft = (report_dir / "report-draft.md").read_text(encoding="utf-8")
    assert "spot-check.md" in draft
    cells = {cell.strip() for line in draft.splitlines() if "|" in line for cell in line.split("|")}
    assert {"26", "14"} <= cells
    assert (report_dir / "spot-check.md").is_file()


def test_results_do_not_serialize_environment_or_key_fields(
    evaluator, tmp_path, project, monkeypatch
):
    marker = "test-only-private-marker"
    monkeypatch.setenv("GEMINI_API_KEY", marker)
    results, output, _ = _run(evaluator, tmp_path, project)
    assert results["records"]

    def check(value):
        if isinstance(value, dict):
            for name, item in value.items():
                assert name.casefold() not in {"env", "environment", "api_key", "gemini_api_key"}
                check(item)
        elif isinstance(value, list):
            for item in value:
                check(item)
        elif isinstance(value, str):
            assert marker not in value

    check(results)
    for path in output.glob("*.md"):
        assert marker not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("read_result", ["failed", "missing"])
def test_baseline_does_not_verify_failed_or_unfinished_read(evaluator, project, read_result):
    events = [json.loads(line) for line in _baseline_stream(project).splitlines()]
    if read_result == "failed":
        events[1]["message"]["content"][0]["is_error"] = True
    else:
        events.pop(1)
    result = evaluator._baseline_result("\n".join(map(json.dumps, events)), project)
    assert [item["verified"] for item in result["citations"]] == [False, False]


def test_baseline_default_read_range_is_clamped_to_file(evaluator, project):
    events = [json.loads(line) for line in _baseline_stream(project).splitlines()]
    read = events[0]["message"]["content"][0]["input"]
    read.pop("offset")
    read.pop("limit")
    result = evaluator._baseline_result("\n".join(map(json.dumps, events)), project)
    assert [item["verified"] for item in result["citations"]] == [True, True]


def test_baseline_unstructured_answer_preserves_text_without_citations(evaluator, project):
    events = [json.loads(line) for line in _baseline_stream(project).splitlines()]
    events[-1]["result"] = "構造化されていない基準回答"

    result = evaluator._baseline_result("\n".join(map(json.dumps, events)), project)

    assert result["answer"] == "構造化されていない基準回答"
    assert result["citations"] == []


def test_baseline_read_outside_root_does_not_create_evidence(evaluator, project, tmp_path):
    outside = tmp_path / "outside.py"
    outside.write_text("公開データ\n", encoding="utf-8")
    events = [json.loads(line) for line in _baseline_stream(project).splitlines()]
    events[0]["message"]["content"][0]["input"]["file_path"] = str(outside)
    result = evaluator._baseline_result("\n".join(map(json.dumps, events)), project)
    assert [item["verified"] for item in result["citations"]] == [False, False]


@pytest.mark.parametrize("qid", ["../outside", "/absolute", "-option"])
def test_run_rejects_question_id_before_creating_output(evaluator, project, tmp_path, qid):
    path = _write_questions(tmp_path, [_question(qid)])
    runner = Mock(side_effect=AssertionError("不正な問題では実行禁止です。"))
    output = tmp_path / "run"
    assert _main(evaluator, _run_args(path, project, output), runner=runner) != 0
    runner.assert_not_called()
    assert not output.exists()


def test_runner_timeout_is_incorrect_without_exposing_exception_output(
    evaluator, project, tmp_path
):
    path = _write_questions(tmp_path, [_question()])
    output = tmp_path / "run"
    runner = Mock(side_effect=subprocess.TimeoutExpired("external", 1, output="private-marker"))
    assert _main(evaluator, _run_args(path, project, output), runner=runner) == 0
    data = json.loads((output / "results.json").read_text(encoding="utf-8"))
    assert len(data["records"]) == 2
    assert all(record["correct"] is False and record["error"] for record in data["records"])
    for record in data["records"]:
        assert "private-marker" not in record["error"]
        assert record["answer"] == ""


def test_subprocess_runner_passes_cwd_timeout_and_discards_stderr(evaluator, project, monkeypatch):
    run = Mock(return_value=subprocess.CompletedProcess(["claude"], 7, stdout="結果"))
    monkeypatch.setattr(subprocess, "run", run)
    assert evaluator._subprocess_runner(["claude"], project, 17) == (7, "結果")
    assert run.call_args.args[0] == ["claude"]
    assert run.call_args.kwargs["cwd"] == project
    assert run.call_args.kwargs["timeout"] == 17
    assert run.call_args.kwargs["stderr"] == subprocess.DEVNULL


def test_run_accepts_existing_empty_output(evaluator, project, tmp_path):
    (tmp_path / "run").mkdir()
    results, output, _ = _run(evaluator, tmp_path, project)
    assert len(results["records"]) == 2
    assert not (output / ".evaluation-running").exists()


@pytest.mark.parametrize("answer", ["", "   "])
def test_empty_agent_answer_is_incorrect_with_reason(evaluator, project, tmp_path, answer):
    results, _, _ = _run(evaluator, tmp_path, project, agent_result=_agent_result(answer=answer))
    agent = next(record for record in results["records"] if record["method"] == "agent")
    assert agent["correct"] is False
    assert agent["error"]


def test_failed_grader_envelope_is_not_accepted(evaluator, project):
    runner = Mock(
        return_value=(
            0,
            json.dumps(
                {
                    "is_error": True,
                    "structured_output": {"correct": True, "reason": "採点未完了"},
                }
            ),
        )
    )
    with pytest.raises(ValueError):
        evaluator._grade(_question(), "回答", runner, project, 17)


def _agy_step(**step: object) -> dict:
    return {"event": "step_update", "step_update": {"step_index": 2, "state": "DONE", **step}}


def _agy_tool_step(tool_name: str, parameters: dict, *, state: str = "DONE") -> dict:
    return _agy_step(
        state=state,
        step_type="tool",
        tool_name=tool_name,
        tool_info={"name": tool_name, "parameters": parameters, "output": "4 lines, 77 bytes"},
    )


def _agy_stream(
    *events: dict, answer: str = "agy 方式の回答", citations: list | None = None
) -> str:
    response = json.dumps({"answer": answer, "citations": citations or []}, ensure_ascii=False)
    result = {"event": "result", "result": {"status": "SUCCESS", "response": response}}
    return "\n".join(json.dumps(event, ensure_ascii=False) for event in (*events, result))


def _save_agy_record(output: Path, qid: str, stream: str, *, code: int = 0) -> None:
    directory = output / "agy" / qid
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "out.jsonl").write_text(stream, encoding="utf-8")
    (directory / "exit").write_text(f"{code}\n", encoding="utf-8")
    (directory / "elapsed_sec").write_text("17.5\n", encoding="utf-8")


def _ingest_args(path: Path, project: Path, output: Path) -> list[str | Path]:
    return ["ingest-agy", "--run", output, "--project", project, "--questions", path]


@pytest.mark.parametrize(
    "parameters,start,end",
    [
        ({"StartLine": 101, "EndLine": 110}, 101, 110),
        ({"StartLine": 990, "EndLine": 1500}, 990, 1000),
        ({"StartLine": 12}, 12, 811),
        ({"StartLine": 900}, 900, 1000),
        ({}, 1, 800),
        ({"EndLine": 930}, 1, 930),
        ({"EndLine": 1500}, 1, 1000),
    ],
)
def test_agy_read_range_uses_inclusive_bounds_and_file_length(
    evaluator: ModuleType, project: Path, parameters: dict, start: int, end: int
) -> None:
    source = project / "src/config.py"
    source.write_text("# 行\n" * 1000, encoding="utf-8")
    stream = _agy_stream(
        _agy_tool_step("read_file", {"Path": str(source), **parameters}),
        citations=[_citation(start, end), _citation(start - 1, start), _citation(end, end + 1)],
    )

    parsed = evaluator._agy_result(stream, project)

    assert [item["verified"] for item in parsed["citations"]] == [True, False, False]
    assert parsed["needs_review"] is False


def test_agy_only_completed_absolute_reads_can_verify_citations(
    evaluator: ModuleType, project: Path
) -> None:
    stream = _agy_stream(
        _agy_tool_step("read_file", {"Path": str(project / "src/config.py")}, state="RUNNING"),
        _agy_tool_step("read_file", {"Path": "src/config.py"}),
        citations=[_citation()],
    )

    assert evaluator._agy_result(stream, project)["citations"][0]["verified"] is False


def test_agy_review_catches_outside_and_eval_paths_in_tool_parameters(
    evaluator: ModuleType, project: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.py"
    outside.write_text("# 外部\n", encoding="utf-8")
    link = project / "external.py"
    link.symlink_to(outside)
    stream = _agy_stream(
        _agy_tool_step("read_file", {"Path": str(link)}),
        _agy_tool_step("list_dir", {"Path": str(outside)}, state="RUNNING"),
        _agy_tool_step("grep_search", {"Options": ["docs/evaluation/repo-understanding"]}),
        citations=[_citation(1, 1, path="external.py")],
    )

    parsed = evaluator._agy_result(stream, project)

    assert parsed["needs_review"] is True
    assert set(parsed["review_reasons"]) == {"コピー外のパス", "評価資料のパス"}
    assert parsed["citations"][0]["verified"] is False


@pytest.mark.parametrize(
    "tool_name",
    [
        "invoke_subagent",
        "define_subagent",
        "browser_subagent",
        "run_workflow",
        "manage_subagents",
        "run_command",
    ],
)
def test_agy_flags_launcher_and_command_steps_even_without_parameters(
    evaluator: ModuleType, project: Path, tool_name: str
) -> None:
    parsed = evaluator._agy_result(
        _agy_stream(_agy_step(step_type="tool", tool_name=tool_name, state="RUNNING")), project
    )

    assert parsed["needs_review"] is True
    assert len(parsed["review_reasons"]) == 1
    assert tool_name in parsed["review_reasons"][0]


def test_agy_sums_done_step_usage_with_cache_and_thinking(
    evaluator: ModuleType, project: Path
) -> None:
    stream = _agy_stream(
        _agy_step(
            step_type="agent_response",
            usage={
                "input_tokens": 20702,
                "output_tokens": 282,
                "thinking_tokens": 205,
                "cache_read_tokens": 0,
                "total_tokens": 20984,
            },
        ),
        _agy_step(
            step_type="agent_response",
            usage={"cache_read_tokens": 101, "cache_creation_tokens": 83},
        ),
        _agy_step(state="RUNNING", usage={"input_tokens": 99999}),
        _agy_step(),
    )

    assert evaluator._agy_result(stream, project)["tokens"] == {
        "input": 20886,
        "output": 487,
        "total": 21373,
    }


@pytest.mark.parametrize(
    "code,answer,status,stop_reason,graded",
    [
        (0, "回答", "complete", None, True),
        (3, "回答", "partial", "print_timeout", True),
        (1, "回答", "failed", None, False),
        (0, "   ", "failed", None, False),
        (3, "", "failed", "print_timeout", False),
    ],
)
def test_ingest_agy_grades_only_complete_or_timeout_records_with_answers(
    evaluator: ModuleType,
    project: Path,
    tmp_path: Path,
    code: int,
    answer: str,
    status: str,
    stop_reason: str | None,
    graded: bool,
) -> None:
    _save_agy_record(tmp_path, "L-01", _agy_stream(answer=answer), code=code)
    (tmp_path / "agy/L-01/err.log").write_text("private-marker\n別の行\n", encoding="utf-8")
    runner = EvaluationRunner(project)

    record = evaluator._ingest_agy_record(_question(), project, tmp_path / "agy/L-01", runner, 17)

    assert record["exit_code"] == code
    assert record["elapsed_sec"] == 17.5
    assert record["status"] == status
    assert record["stop_reason"] == stop_reason
    assert record["correct"] is graded
    assert bool(record["error"]) is not graded
    assert "private-marker" not in json.dumps(record)
    assert len(runner.grade_prompts) == int(graded)


def test_ingest_agy_adds_failed_record_for_missing_question_directory(
    evaluator: ModuleType, project: Path, tmp_path: Path
) -> None:
    _, output, _ = _run(evaluator, tmp_path, project)
    runner = Mock(side_effect=AssertionError("記録がない問題は採点できません。"))
    args = _ingest_args(tmp_path / "questions.yaml", project, output)

    assert _main(evaluator, [*args, "--confirm-real-api"], runner=runner) == 0

    runner.assert_not_called()
    saved = json.loads((output / "results.json").read_text(encoding="utf-8"))
    record = saved["records"][-1]
    assert record["method"] == "agy" and record["status"] == "failed" and record["error"]
    assert saved["summary"]["overall"]["agy"]["accuracy"] == 0


@pytest.mark.parametrize("confirmed", [True, False])
def test_ingest_agy_requires_run_results_and_confirmation(
    evaluator: ModuleType, project: Path, tmp_path: Path, confirmed: bool
) -> None:
    if confirmed:
        path = _write_questions(tmp_path, [_question()])
        output = tmp_path / "run"
        output.mkdir()
    else:
        _, output, _ = _run(evaluator, tmp_path, project)
        path = tmp_path / "questions.yaml"
    _save_agy_record(output, "L-01", _agy_stream())
    runner = Mock(side_effect=AssertionError("取り込みの前提を満たしていません。"))
    args = _ingest_args(path, project, output)
    if confirmed:
        args.append("--confirm-real-api")

    assert _main(evaluator, args, runner=runner) != 0

    runner.assert_not_called()


def _prepare_runner(project: Path, *, invalid_member: tarfile.TarInfo | None = None) -> Mock:
    def git(argv: list[str], cwd: Path, timeout: float) -> tuple[int, str]:
        assert "agy" not in argv and cwd == project and timeout > 0
        commit = "a" * 40
        if argv[:2] == ["git", "rev-parse"]:
            assert argv == ["git", "rev-parse", "--verify", "--end-of-options", "release^{commit}"]
            return 0, commit + "\n"
        assert argv[:3] == ["git", "archive", "--format=tar"] and argv[-1] == commit
        archive = argv[3].removeprefix("--output=")
        with tarfile.open(archive, "w") as bundle:
            bundle.add(project / "src", arcname="src")
            evaluation_file = tarfile.TarInfo("docs/evaluation/repo-understanding/questions.yaml")
            evidence = b"expected_points: private-marker\n"
            evaluation_file.size = len(evidence)
            bundle.addfile(evaluation_file, BytesIO(evidence))
            if invalid_member is not None:
                bundle.addfile(invalid_member)
        return 0, ""

    return Mock(side_effect=git)


def _prepare_args(project: Path, copy: Path) -> list[str | Path]:
    return ["prepare", "--commit", "release", "--project", project, "--out", copy]


@pytest.mark.parametrize("existing", [True, False])
def test_prepare_exports_commit_and_excludes_evaluation_set(
    evaluator: ModuleType,
    project: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    existing: bool,
) -> None:
    copy = tmp_path / "copy"
    if existing:
        copy.mkdir()
    runner = _prepare_runner(project)

    assert _main(evaluator, _prepare_args(project, copy), runner=runner) == 0

    assert capsys.readouterr().out == "a" * 40 + "\n"
    assert {path.relative_to(copy).as_posix() for path in copy.rglob("*") if path.is_file()} == {
        "src/config.py"
    }
    assert not (copy / "docs/evaluation/repo-understanding").exists()
    assert runner.call_count == 2


@pytest.mark.parametrize("kind", ["absolute", "traversal", "symlink", "hardlink"])
def test_prepare_rejects_unsafe_tar_members_without_publishing_copy(
    evaluator: ModuleType, project: Path, tmp_path: Path, kind: str
) -> None:
    outside = tmp_path / "outside.py"
    if kind in ("symlink", "hardlink"):
        member = tarfile.TarInfo("linked.py")
        member.type = tarfile.SYMTYPE if kind == "symlink" else tarfile.LNKTYPE
        member.linkname = "src/config.py"
    else:
        member = tarfile.TarInfo(str(outside) if kind == "absolute" else "../../outside.py")
    copy = tmp_path / "copy"
    copy.mkdir()

    assert (
        _main(
            evaluator,
            _prepare_args(project, copy),
            runner=_prepare_runner(project, invalid_member=member),
        )
        != 0
    )

    assert list(copy.iterdir()) == []
    assert not outside.exists()


@pytest.mark.parametrize("command", ["prepare", "prompts"])
def test_prepare_and_prompts_refuse_nonempty_output(
    evaluator: ModuleType, project: Path, tmp_path: Path, command: str
) -> None:
    output = tmp_path / "used"
    output.mkdir()
    existing = output / "existing"
    existing.write_text("再利用しない", encoding="utf-8")
    path = _write_questions(tmp_path, [_question()])
    args = (
        _prepare_args(project, output)
        if command == "prepare"
        else [command, "--questions", path, "--out", output]
    )
    runner = Mock(side_effect=AssertionError("使用済みの出力先では実行できません。"))

    assert _main(evaluator, args, runner=runner) != 0

    runner.assert_not_called()
    assert list(output.iterdir()) == [existing]


@pytest.mark.parametrize("methods", ["agy", "baseline,agy", "agent", "baseline,baseline", ""])
def test_run_rejects_unsupported_methods_or_agent_without_profile_before_execution(
    evaluator: ModuleType, project: Path, tmp_path: Path, methods: str
) -> None:
    path = _write_questions(tmp_path, [_question()])
    output = tmp_path / "run"
    runner = Mock(side_effect=AssertionError("方式を検証するまで実行できません。"))

    assert (
        _main(
            evaluator,
            _run_args(path, project, output, profile=None, methods=methods),
            runner=runner,
        )
        != 0
    )

    runner.assert_not_called()
    assert not output.exists()


def test_run_rejects_output_with_non_prompt_files_under_agy(
    evaluator: ModuleType, project: Path, tmp_path: Path
) -> None:
    output = tmp_path / "run"
    path = _write_questions(tmp_path, [_question()])
    assert _main(evaluator, ["prompts", "--questions", path, "--out", output]) == 0
    _save_agy_record(output, "L-01", _agy_stream())
    runner = Mock(side_effect=AssertionError("プロンプト以外の記録があります。"))

    assert _main(evaluator, _run_args(path, project, output), runner=runner) != 0

    runner.assert_not_called()
    assert not (output / "results.json").exists()


def test_agent_profile_named_agy_remains_an_option_value(
    evaluator: ModuleType, project: Path, tmp_path: Path
) -> None:
    path = _write_questions(tmp_path, [_question()])
    output = tmp_path / "run"
    runner = EvaluationRunner(project, profile="agy")
    args = _run_args(path, project, output, profile="agy", methods="agent")

    assert _main(evaluator, args, runner=runner) == 0

    records = json.loads((output / "results.json").read_text(encoding="utf-8"))["records"]
    assert [record["method"] for record in records] == ["agent"]
    assert len(runner.calls) == 2


def test_adoption_evaluates_each_present_target_against_baseline(evaluator: ModuleType) -> None:
    records = [
        _record("agy", verified=(False,)),
        _record("agent"),
        _record("baseline"),
    ]

    summary = evaluator.summarize(records)

    assert list(summary["overall"]) == ["baseline", "agent", "agy"]
    assert summary["adoption"] == {
        "agent": {"accepted": True, "accuracy_ok": True, "citations_ok": True},
        "agy": {"accepted": False, "accuracy_ok": True, "citations_ok": False},
    }
    assert evaluator.summarize(records[1:2])["adoption"]["agent"]["accuracy_ok"] is False


def test_report_regenerates_legacy_two_method_results_without_agy_row(
    evaluator: ModuleType, tmp_path: Path
) -> None:
    previous = REPO_ROOT / "docs/evaluation/repo-understanding/2026-11-27/results.json"
    runner = Mock(side_effect=AssertionError("保存結果から再生成します。"))

    assert (
        _main(evaluator, ["report", "--results", previous, "--out", tmp_path], runner=runner) == 0
    )

    runner.assert_not_called()
    saved = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert list(saved["summary"]["overall"]) == ["baseline", "agent"]
    assert list(saved["summary"]["adoption"]) == ["agent"]
    draft = (tmp_path / "report-draft.md").read_text(encoding="utf-8")
    assert "| agy |" not in draft
    assert "- agent は " in draft and "- agy は " not in draft


def test_all_subcommands_follow_agy_workflow_without_passing_agy_to_runner(
    evaluator: ModuleType, project: Path, tmp_path: Path
) -> None:
    question = _question()
    path = _write_questions(tmp_path, [question])
    copy = tmp_path / "copy"
    output = tmp_path / "run"
    report = tmp_path / "report"
    prepare_runner = _prepare_runner(project)
    evaluation_runner = EvaluationRunner(copy)

    def guard(argv: list[str], cwd: Path, timeout: float) -> tuple[int, str]:
        assert "agy" not in argv
        if argv[0] == "git":
            return prepare_runner(argv, cwd, timeout)
        return evaluation_runner(argv, cwd, timeout)

    assert _main(evaluator, _prepare_args(project, copy), runner=guard) == 0
    assert _main(evaluator, ["check", "--questions", path, "--project", copy], runner=guard) == 0
    assert _main(evaluator, ["prompts", "--questions", path, "--out", output], runner=guard) == 0
    assert (
        _main(
            evaluator, _run_args(path, copy, output, profile=None, methods="baseline"), runner=guard
        )
        == 0
    )
    baseline_args, _ = evaluation_runner.calls
    prefix = (
        "Use only the built-in tools (grep_search, find_by_name, list_dir, view_file). Do not use run_command.\n"
        "IMPORTANT: Do not ask any clarifying questions. Provide your best answer based on the available information.\n"
    )
    prompt = (output / "agy/L-01/prompt.txt").read_text(encoding="utf-8")
    assert prompt == prefix + baseline_args[-1]
    assert question["expected_points"][0] not in prompt
    assert question["evidence"][0]["contains"] not in prompt
    assert sorted(
        path.relative_to(output / "agy").as_posix() for path in (output / "agy").rglob("*")
    ) == ["L-01", "L-01/prompt.txt"]
    previous = json.loads((output / "results.json").read_text(encoding="utf-8"))
    assert [item["method"] for item in previous["records"]] == ["baseline"]
    assert previous["records"][0]["citations"][0]["verified"] is True
    assert previous["summary"]["adoption"] == {}
    _save_agy_record(
        output,
        "L-01",
        _agy_stream(
            _agy_tool_step("read_file", {"Path": str(copy / "src/config.py")}),
            _agy_tool_step("run_command", {}),
            citations=[_citation()],
        ),
    )
    ingest = [
        *_ingest_args(path, copy, output),
        "--agy-model",
        "eval-model",
        "--agy-version",
        "1.5.13",
        "--timeout-sec",
        "42",
        "--confirm-real-api",
    ]
    assert _main(evaluator, ingest, runner=guard) == 0
    saved = json.loads((output / "results.json").read_text(encoding="utf-8"))
    assert saved["metadata"] == {"agy_model": "eval-model", "agy_version": "1.5.13"}
    assert saved["records"][:1] == previous["records"]
    agy = saved["records"][1]
    assert agy["citations"][0]["verified"] is True and agy["needs_review"] is True
    assert saved["summary"]["overall"]["agy"]["needs_review"] == 1
    assert saved["summary"]["overall"]["agy"]["questions"] == 1
    assert saved["summary"]["adoption"]["agy"]["accepted"] is True
    assert len(evaluation_runner.calls) == 3
    assert "run_command の呼び出し" in (output / "spot-check.md").read_text(encoding="utf-8")
    draft = (output / "report-draft.md").read_text(encoding="utf-8")
    assert "要確認の問題数" in draft and "eval-model" in draft and "1.5.13" in draft
    assert "- agy は 採用" in draft
    assert _main(evaluator, ingest, runner=guard) != 0
    assert (
        _main(
            evaluator,
            ["report", "--results", output / "results.json", "--out", report],
            runner=guard,
        )
        == 0
    )
    assert len(evaluation_runner.calls) == 3
    assert (report / "results.json").read_bytes() == (output / "results.json").read_bytes()
    assert (report / "report-draft.md").read_text(encoding="utf-8") == draft
