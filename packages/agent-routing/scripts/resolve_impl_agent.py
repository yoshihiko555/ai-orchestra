#!/usr/bin/env python3
"""パス、担当、判定理由、テスト判定（test または -）を TSV で出力する。"""

from __future__ import annotations

import argparse
import os
import sys
import unicodedata
from pathlib import Path

_script_path = Path(__file__).resolve()
for _hooks_dir in (_script_path.parents[1] / "hooks", _script_path.parents[2] / "core" / "hooks"):
    if str(_hooks_dir) not in sys.path:
        sys.path.insert(0, str(_hooks_dir))

from route_config import (
    classify_impl_path,
    installed_agents,
    load_impl_settings,
    resolve_impl_agent_with_details,
    validated_impl_code_extensions,
)


def _has_forbidden_char(path: str) -> bool:
    for char in path:
        category = unicodedata.category(char)
        if category.startswith("C") or category in {"Zl", "Zp"}:
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", metavar="DIR", help="プロジェクトのディレクトリ")
    parser.add_argument("paths", metavar="PATH", nargs="+", help="担当を調べるファイルのパス")
    args = parser.parse_args()

    supplied_paths = args.paths if args.project is None else [args.project, *args.paths]
    if any(_has_forbidden_char(path) for path in supplied_paths):
        parser.error("パスに制御文字（タブ・改行など）は使えません")

    project = args.project
    if project is None:
        project = os.environ.get("CLAUDE_PROJECT_DIR") or "."
    try:
        project_dir = Path(project).resolve(strict=True)
        if not project_dir.is_dir():
            parser.error("プロジェクトのディレクトリが見つかりません")
    except (OSError, RuntimeError, ValueError):
        parser.error("プロジェクトのディレクトリが見つかりません")

    try:
        settings = load_impl_settings(project_dir)
    except Exception:
        print("resolve_impl_agent: 設定を読めなかったため、既定値で解きました", file=sys.stderr)
        settings = {}

    try:
        available_agents = installed_agents(project_dir)
    except OSError:
        available_agents = None

    for arg in args.paths:
        relative, reason = classify_impl_path(project_dir, arg)
        test_marker = "-"
        if relative is None:
            agent, source = "-", reason
        elif relative.suffix.lower() not in validated_impl_code_extensions(settings):
            agent, source = "-", "not_code"
        else:
            agent, source, is_test_path = resolve_impl_agent_with_details(
                relative.as_posix(), settings, available_agents
            )
            if is_test_path:
                test_marker = "test"
        print(f"{arg}\t{agent}\t{source}\t{test_marker}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
