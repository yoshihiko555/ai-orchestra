"""Maker の報告ファイルを読み取り、保存できる形に整える。"""

from __future__ import annotations

import json
import os
import re
import stat
import unicodedata
from collections.abc import Callable
from pathlib import Path

MAX_REPORT_FILES = 5
MAX_REPORT_BYTES = 4096
MAX_SUMMARY_CHARS = 300
MAX_STATE_REPORTS = 20
REPORT_KINDS = ("task", "environment")
UNSPECIFIED_KIND = "unspecified"
STORED_REPORT_KINDS = (*REPORT_KINDS, UNSPECIFIED_KIND)

_ANSI_ESCAPE_RE = re.compile(
    r"(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c)"
    r"|(?:\x1b[PX^_]|[\x90\x98\x9e\x9f])[^\x1b\x9c]*(?:\x1b\\|\x9c)"
    r"|(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
    r"|\x1b[ -/]*[0-~]"
)
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]")
_PRIVATE_KEY_HEADER_RE = re.compile(
    r"-----BEGIN (?:(?:RSA|OPENSSH|EC|DSA|ENCRYPTED) )?PRIVATE KEY-----"
)


def sanitize_summary(summary: str, redact: Callable[[str], str]) -> str:
    """本文を 1 行に整え、伏せ字化してから文字数を制限する。"""
    text = _CONTROL_RE.sub(" ", _ANSI_ESCAPE_RE.sub(" ", summary))
    text = "".join(" " if unicodedata.category(ch) == "Cf" else ch for ch in text)
    text = redact(" ".join(text.split()))
    if header := _PRIVATE_KEY_HEADER_RE.search(text):
        text = text[: header.start()] + "[REDACTED]"
    return text[:MAX_SUMMARY_CHARS].rstrip()


def collect_reports(
    directory: Path, redact: Callable[[str], str]
) -> tuple[list[dict[str, str]], int]:
    """名前順に通常ファイルを読み、読み飛ばした件数も返す。"""
    try:
        directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return [], 0
    try:
        try:
            names = sorted(os.listdir(directory_fd))
        except OSError:
            return [], 0
        reports: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        file_count = skipped = 0
        for name in names:
            if file_count >= MAX_REPORT_FILES:
                skipped += 1
                continue
            try:
                if not stat.S_ISREG(os.lstat(name, dir_fd=directory_fd).st_mode):
                    skipped += 1
                    continue
            except OSError:
                skipped += 1
                continue
            file_count += 1
            raw = _read_report(directory_fd, name)
            if raw is None:
                skipped += 1
                continue
            kind, summary = _parse_report(raw)
            summary = sanitize_summary(summary, redact)
            if summary and (kind, summary) not in seen:
                seen.add((kind, summary))
                reports.append({"kind": kind, "summary": summary})
        return reports, skipped
    finally:
        os.close(directory_fd)


def _read_report(directory_fd: int, name: str) -> str | None:
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        file_fd = os.open(name, flags, dir_fd=directory_fd)
        with os.fdopen(file_fd, "rb", buffering=0) as stream:
            # lstat から open までにファイルが入れ替わる場合も確認する。
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None
            return stream.read(MAX_REPORT_BYTES).decode("utf-8", errors="replace")
    except OSError:
        return None


def _parse_report(raw: str) -> tuple[str, str]:
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return UNSPECIFIED_KIND, raw
    if isinstance(data, dict):
        kind, summary = data.get("kind"), data.get("summary")
        if kind in REPORT_KINDS and isinstance(summary, str):
            return kind, summary
    return UNSPECIFIED_KIND, raw
