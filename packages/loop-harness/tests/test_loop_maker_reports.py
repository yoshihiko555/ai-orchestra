"""Maker の報告ファイルの読み取り上限と伏せ字化を検証する。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from tests.module_loader import load_module

lc = load_module("loop_common_maker_reports_tests", "packages/loop-harness/lib/loop_common.py")
reports = lc.lmr


def _write_report(path: Path, summary: str, kind: str = "task") -> None:
    path.write_text(json.dumps({"kind": kind, "summary": summary}), encoding="utf-8")


def test_maker_reports_skip_symlinks_directories_fifos_and_unreadable_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "outside.json"
    _write_report(outside, "outside")
    directory = tmp_path / "reports"
    directory.mkdir()
    (directory / "a-link.json").symlink_to(outside)
    (directory / "b-directory.json").mkdir()
    os.mkfifo(directory / "c-fifo.json")
    _write_report(directory / "d-unreadable.json", "unreadable")
    _write_report(directory / "e-regular.json", "missing test tool")
    real_open = os.open

    def deny_one_file(path: str | Path, flags: int, *, dir_fd: int | None = None) -> int:
        if path == "d-unreadable.json":
            raise PermissionError("cannot open report")
        assert flags & os.O_NOFOLLOW
        return real_open(path, flags, dir_fd=dir_fd)

    monkeypatch.setattr(reports.os, "open", deny_one_file)
    assert reports.collect_reports(directory, lc.redact) == (
        [{"kind": "task", "summary": "missing test tool"}],
        4,
    )


def test_maker_reports_read_at_most_five_regular_files_in_name_order(tmp_path: Path) -> None:
    (tmp_path / "00-directory").mkdir()
    for index in reversed(range(7)):
        _write_report(tmp_path / f"{index + 1:02}.json", f"problem {index}")

    assert reports.collect_reports(tmp_path, lc.redact) == (
        [{"kind": "task", "summary": f"problem {index}"} for index in range(5)],
        3,
    )


def test_unreadable_regular_report_counts_toward_five_file_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_report(tmp_path / "00.json", "unreadable")
    for index in range(1, 6):
        _write_report(tmp_path / f"{index:02}.json", f"problem {index}")
    read_report = reports._read_report

    def read(directory_fd: int, name: str) -> str | None:
        if name == "00.json":
            return None
        return read_report(directory_fd, name)

    monkeypatch.setattr(reports, "_read_report", read)
    assert reports.collect_reports(tmp_path, lc.redact) == (
        [{"kind": "task", "summary": f"problem {index}"} for index in range(1, 5)],
        2,
    )


def test_maker_report_reads_only_four_kib_and_replaces_invalid_utf8(tmp_path: Path) -> None:
    prefix = b'{"kind":"task","summary":"read only this"}'
    (tmp_path / "large.json").write_bytes(
        prefix + b" " * (reports.MAX_REPORT_BYTES - len(prefix)) + b"extra bytes"
    )
    (tmp_path / "raw.json").write_bytes(b"raw\xfftext")

    assert reports.collect_reports(tmp_path, lc.redact) == (
        [
            {"kind": "task", "summary": "read only this"},
            {"kind": "unspecified", "summary": "raw\ufffdtext"},
        ],
        0,
    )


@pytest.mark.parametrize(
    "raw",
    [
        "invalid json",
        '{"kind":"other","summary":"problem"}',
        '{"kind":"task","summary":["problem"]}',
        '{"kind":["task"],"summary":"problem"}',
    ],
)
def test_maker_report_falls_back_to_raw_text_for_invalid_json_or_fields(
    tmp_path: Path, raw: str
) -> None:
    (tmp_path / "fallback.json").write_text(raw, encoding="utf-8")

    assert reports.collect_reports(tmp_path, lc.redact) == (
        [{"kind": "unspecified", "summary": raw}],
        0,
    )


def test_maker_reports_strip_controls_ansi_and_newlines_and_deduplicate(tmp_path: Path) -> None:
    _write_report(
        tmp_path / "a.json",
        "\x00\x1b[31mtool\x1b[0m\r\n\u2028\u2029\x85\x7f\x9dtitle\x07"
        "\x1b]title\x1b\\missing\ud800\t ",
    )
    _write_report(tmp_path / "b.json", "tool missing")
    _write_report(tmp_path / "c.json", "tool   missing", "environment")
    _write_report(tmp_path / "d.json", "\x00\x9b32m\u2028 ")

    assert reports.collect_reports(tmp_path, lc.redact) == (
        [
            {"kind": "task", "summary": "tool missing"},
            {"kind": "environment", "summary": "tool missing"},
        ],
        0,
    )


def test_maker_report_redacts_secret_before_truncation(tmp_path: Path) -> None:
    secret = "ghp_" + "X" * 36
    prefix = "x" * (reports.MAX_SUMMARY_CHARS - 7) + " "
    _write_report(tmp_path / "a.json", f"auth failed for {secret}")
    _write_report(tmp_path / "b.json", prefix + secret)

    result, skipped = reports.collect_reports(tmp_path, lc.redact)

    assert skipped == 0
    assert result[0]["summary"] == "auth failed for [REDACTED]"
    assert result[1]["summary"] == (prefix + "[REDACTED]")[: reports.MAX_SUMMARY_CHARS]
    assert "ghp_" not in result[1]["summary"]


def test_maker_report_replaces_unicode_format_characters_with_spaces(tmp_path: Path) -> None:
    _write_report(tmp_path / "report.json", "tool\u202e\u200b missing\u2066today")

    assert reports.collect_reports(tmp_path, lc.redact) == (
        [{"kind": "task", "summary": "tool missing today"}],
        0,
    )


def test_maker_report_redacts_unterminated_private_key(tmp_path: Path) -> None:
    header = "-----BEGIN ENCRYPTED PRIVATE KEY-----\n"
    (tmp_path / "report.txt").write_text(header + "x" * (5000 - len(header)), encoding="utf-8")

    assert reports.collect_reports(tmp_path, lc.redact) == (
        [{"kind": "unspecified", "summary": "[REDACTED]"}],
        0,
    )


def test_maker_report_redacts_complete_private_key_and_preserves_trailing_text(
    tmp_path: Path,
) -> None:
    _write_report(
        tmp_path / "report.json",
        "found key\n-----BEGIN RSA PRIVATE KEY-----\nfake-key-body\n"
        "-----END RSA PRIVATE KEY-----\nwhile checking setup",
    )

    assert reports.collect_reports(tmp_path, lc.redact) == (
        [{"kind": "task", "summary": "found key [REDACTED] while checking setup"}],
        0,
    )
