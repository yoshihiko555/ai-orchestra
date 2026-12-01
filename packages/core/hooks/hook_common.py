#!/usr/bin/env python3
"""hooks 間で共有する汎用ユーティリティ関数。"""

from __future__ import annotations

import functools
import json
import os
import re
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from typing import Any, Literal

_AMBIENT_GIT_ENV_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_PREFIX",
)
GIT_COMMAND_TIMEOUT_SECONDS = 5

# CLI ツール設定（cli-tools.yaml）が読めない場合のフォールバック既定値（SSOT）。
#
# 正本は常に cli-tools.yaml。これらは config が「読めない／キーが無い」障害時のみ
# 使われる最終安全網であり、各 hook がここを参照することで既定値の散在を防ぐ。
#
# 重要: これらは cli-tools.yaml と意図的に独立しており、yaml のモデルを変更しても
# ここを同期する必要はない（同期を強制するテストも置かない）。役割は「正本が読めない
# 障害時にとにかく何か動く値を返す」こと。値が多少古くても安全網としては許容する。
DEFAULT_CODEX_MODEL = "gpt-6.2-sol"
DEFAULT_CODEX_SANDBOX_ANALYSIS = "read-only"
DEFAULT_CODEX_SANDBOX_IMPLEMENTATION = "workspace-write"
ALLOWED_CODEX_SANDBOXES = ("read-only", "workspace-write")
DEFAULT_CODEX_FLAGS = ""
# `.claude/rules/codex-delegation.md` の「Bash サンドボックス制約」条件 2 に
# 基づく fail-closed 判定。`--full-auto` も実 CLI で read-only を
# workspace-write に拡張するため、codex.flags に含まれる場合は Codex を無効化する。
CODEX_BYPASS_FLAGS = ("--dangerously-bypass-approvals-and-sandbox", "--yolo", "--full-auto")
# シェルへ未引用のまま渡される codex.flags / codex.model の許可文字集合。
# 引用符・$・バッククォート・バックスラッシュ・; | & < > ( ) ・改行を含め、
# Bash のワード分割/クォート除去で Python 側の str.split() 判定を欺けそうな
# 文字を一切許可しない（.claude/rules/codex-delegation.md の
# 「Bash サンドボックス制約」条件 2）。
_CODEX_FLAGS_SAFE_PATTERN = re.compile(r"[A-Za-z0-9_.,:/@+=\- ]*")
_CODEX_MODEL_SAFE_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.,:/@+=\-]*")
_CLI_DISABLED_VALUES = frozenset({"false", "off", "no", "0", "disabled"})
_CLI_ENABLED_VALUES = frozenset({"true", "on", "yes", "1", "enabled"})
LEGACY_CLI_TOOLS = ("gemini",)


def deep_merge(base: dict, override: dict) -> dict:
    """override の値で base を再帰的に上書きする。"""
    result = dict(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def find_package_config(package_name: str, filename: str, project_dir: str) -> str:
    """パッケージ config パスを解決する。

    探索順:
    1. {project_dir}/.claude/config/{package_name}/{filename}
    2. $AI_ORCHESTRA_DIR/packages/{package_name}/config/{filename}
    """
    project_path = os.path.join(project_dir, ".claude", "config", package_name, filename)
    if os.path.isfile(project_path):
        return project_path

    orchestra_dir = os.environ.get("AI_ORCHESTRA_DIR", "")
    if orchestra_dir:
        orchestra_path = os.path.join(orchestra_dir, "packages", package_name, "config", filename)
        if os.path.isfile(orchestra_path):
            return orchestra_path

    return ""


def _read_config_file(path: str) -> dict:
    """拡張子に応じて JSON または YAML を読み込む。失敗時は空辞書を返す。"""
    if not path or not os.path.isfile(path):
        return {}
    ext = os.path.splitext(path)[1].lower()
    if ext in (".yaml", ".yml"):
        try:
            import yaml

            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {}
    return read_json_safe(path)


def _find_local_config_path(
    package_name: str, filename: str, project_dir: str, base_path: str
) -> str:
    """local override ファイルのパスを解決する（存在しなくてもパス文字列を返す）。

    探索順:
    1. {project_dir}/.claude/config/{package_name}/{name}.local.{ext}
    2. base_path と同じディレクトリ（フォールバック）
    """
    name, ext = os.path.splitext(filename)
    local_filename = f"{name}.local{ext}"

    project_local = os.path.join(project_dir, ".claude", "config", package_name, local_filename)
    if os.path.isfile(project_local):
        return project_local
    return os.path.join(os.path.dirname(base_path), local_filename)


def load_package_config(package_name: str, filename: str, project_dir: str) -> dict:
    """パッケージ config を読み込み、.local.{ext} があればマージする。

    local override の探索順は ``_find_local_config_path`` を参照。
    """
    base_path = find_package_config(package_name, filename, project_dir)
    if not base_path:
        return {}

    base = _read_config_file(base_path)
    local_path = _find_local_config_path(package_name, filename, project_dir, base_path)
    local = _read_config_file(local_path)

    if local:
        return deep_merge(base, local)
    return base


def has_project_config(package_name: str, filename: str, project_dir: str) -> bool:
    """project 自身が package config を明示導入しているかを返す。

    project の ``.claude/config/{package_name}/{filename}`` またはその
    ``.local.{ext}`` が実在するかどうかで判定する（``.local.*`` のみが単独で
    存在する場合も True。中身の妥当性は問わない）。両方とも無い場合、
    ``load_package_config`` は ``$AI_ORCHESTRA_DIR`` 配下のパッケージ同梱
    フォールバックを返すが、それは「project がこのパッケージ（例:
    agent-routing）を明示的に導入した」ことを意味しない。

    codex-suggestions を agent-routing 無しで導入した project（manifest の
    depends は core のみ）には project-local な cli-tools.yaml が存在しない。
    その場合に ``load_package_config`` のパッケージ同梱フォールバックへ
    フォールスルーし、フォールバック内の ``codex.enabled: true`` を
    「project が明示有効化した」と誤認しないよう、opt-in が必須な呼び出し元
    （EV-15, Issue #129 PR #247 レビュー指摘）はこの関数で事前ガードする。

    Args:
        package_name: パッケージ名（例: ``agent-routing``）。
        filename: base 設定ファイル名（例: ``cli-tools.yaml``）。
        project_dir: プロジェクトディレクトリ。空文字の場合は無条件で False
            （カレントディレクトリの ``.claude/config/...`` を誤検出しないため）。

    Returns:
        project の base または local 設定ファイルが実在すれば True。
    """
    if not project_dir:
        return False

    project_path = os.path.join(project_dir, ".claude", "config", package_name, filename)
    if os.path.isfile(project_path):
        return True

    name, ext = os.path.splitext(filename)
    local_path = os.path.join(project_dir, ".claude", "config", package_name, f"{name}.local{ext}")
    return os.path.isfile(local_path)


def load_cli_tools_config(project_dir: str) -> dict:
    """base と local の上書きをマージし、旧キーは警告のため resolver へ渡す。"""
    return load_package_config("agent-routing", "cli-tools.yaml", project_dir)


def normalize_agent_tool(tool: str) -> str:
    """配布終了 CLI の tool 値を直接実行へ読み替える。"""
    return "claude-direct" if tool in LEGACY_CLI_TOOLS else tool


def legacy_routing_notes(agent_name: str, configured_tool: str, config: dict) -> list[str]:
    """旧キーの値を表示せず、local 設定の移行を案内する。"""
    keys = [f"{key}:" for key in LEGACY_CLI_TOOLS if key in config]
    if configured_tool in LEGACY_CLI_TOOLS:
        keys.append(f"agents.{agent_name}.tool ({configured_tool})")
    return [
        f"gemini is treated as claude-direct. Remove {key} from cli-tools.local.yaml."
        for key in keys
    ]


def is_cli_enabled(cli_name: str, config: dict, default: bool = True) -> bool:
    """CLI が有効かどうかを返す。

    真偽値・整数・None は ``bool()`` で判定する。文字列は前後の空白を除き、
    小文字にして有効・無効を表す語と照合する。未知の文字列、その他の型、
    セクションやキーの省略、mapping 以外のセクションには ``default`` を使う。
    呼び出し側が ``default`` を指定しなければ True（既存呼び出し元との後方互換）。

    元々 agent-routing パッケージが所有していたが、codex-suggestions /
    image-generation など agent-routing に依存しないパッケージからも
    利用するため core に引き上げた。route_config.is_cli_enabled はここからの
    re-export として後方互換を維持する。

    codex-suggestions は 2026-07-03 人間レビュー裁定（Issue #129, EV-15）により
    ``codex`` セクション未定義時はデフォルト無効（``default=False``）として
    呼び出す。他パッケージ（agent-routing /
    image-generation 等）の呼び出しには影響しない（それらは default 省略で
    従来どおり True）。
    """
    section = config.get(cli_name, {})
    if not isinstance(section, Mapping):
        return default

    enabled = section.get("enabled", default)
    if enabled is None or isinstance(enabled, int):
        return bool(enabled)
    if isinstance(enabled, str):
        normalized = enabled.strip().lower()
        if normalized in _CLI_DISABLED_VALUES:
            return False
        if normalized in _CLI_ENABLED_VALUES:
            return True
    return default


def _agent_config(agent_name: str, config: dict) -> dict:
    """指定エージェントの設定を取得し、mapping でない場合は空の設定を返す。"""
    if not isinstance(config, dict):
        return {}
    agents = config.get("agents", {})
    if not isinstance(agents, dict):
        return {}
    agent_config = agents.get(agent_name, {})
    return agent_config if isinstance(agent_config, dict) else {}


def configured_agent_tool(agent_name: str, config: dict) -> str:
    """読み替えや CLI 無効時の解決前の、設定された tool を返す。"""
    return _agent_config(agent_name, config).get("tool", "claude-direct")


def get_agent_tool(agent_name: str, config: dict) -> str:
    """config から指定エージェントの tool を取得。CLI 無効時は claude-direct にフォールバック。"""
    tool = configured_agent_tool(agent_name, config)
    tool = normalize_agent_tool(tool)

    if tool in ("api", "antigravity"):
        return resolve_agent_routing(agent_name, config)["tool"]

    # CLI 無効時のフォールバック
    if tool == "codex" and not is_cli_enabled("codex", config):
        return "claude-direct"

    return tool


def resolve_agent_sandbox(agent_name: str, config: dict, purpose: str = "analysis") -> str:
    """エージェント別上書きと用途別設定から Codex sandbox を解決する。"""
    safe_config = config if isinstance(config, dict) else {}

    agents = safe_config.get("agents", {})
    agent_config = agents.get(agent_name, {}) if isinstance(agents, dict) else {}
    if isinstance(agent_config, dict):
        agent_sandbox = agent_config.get("sandbox")
        if isinstance(agent_sandbox, str) and agent_sandbox:
            return agent_sandbox

    codex = safe_config.get("codex", {})
    codex = codex if isinstance(codex, dict) else {}
    sandboxes = codex.get("sandbox", {})
    if isinstance(sandboxes, dict):
        purpose_sandbox = sandboxes.get(purpose)
        if isinstance(purpose_sandbox, str) and purpose_sandbox:
            return purpose_sandbox

    if purpose == "implementation":
        return DEFAULT_CODEX_SANDBOX_IMPLEMENTATION
    return DEFAULT_CODEX_SANDBOX_ANALYSIS


def find_codex_sandbox_override(flags: str) -> str | None:
    """Return the first token in ``flags`` that could override the resolved --sandbox value.

    Detects (in this order, first match wins):
    (a) an exact match against CODEX_BYPASS_FLAGS (e.g. "--full-auto", "--yolo",
        "--dangerously-bypass-approvals-and-sandbox").
    (b) any token whose lowercased form contains the substring "sandbox" (covers "--sandbox",
        "--sandbox=<value>", "sandbox_mode=<value>" as produced by "-c sandbox_mode=..." or
        "--config=sandbox_mode=...", and incidentally re-covers (a)'s
        "--dangerously-bypass-approvals-and-sandbox").
    (c) Codex CLI's short "-s" sandbox flag: the token equals "-s", or the token starts with "-s"
        and does NOT start with "--" (covers the concatenated short form
        "-sdanger-full-access"). This must not false-positive on long-form flags like
        "--skip-git-repo-check" (which starts with "--", so excluded by the
        "not startswith('--')" guard).

    Splits ``flags`` on whitespace via ``str.split()`` (no shell-quoting awareness needed here;
    this is a defense-in-depth heuristic, not a shell parser).
    """
    tokens = flags.split()
    for token in tokens:
        if token in CODEX_BYPASS_FLAGS:
            return token
    for token in tokens:
        if "sandbox" in token.lower():
            return token
    for token in tokens:
        if token == "-s" or (token.startswith("-s") and not token.startswith("--")):
            return token
    return None


def _resolve_codex_section(
    agent_name: str,
    agent_config: dict,
    configured_tool: str,
    config: dict,
) -> tuple[dict | None, list[str]]:
    """Build the `codex` sub-dict for resolve_agent_routing, or (None, notes) if fail-closed."""
    codex_config = config.get("codex", {})
    codex_config = codex_config if isinstance(codex_config, dict) else {}
    notes: list[str] = []
    is_valid = True

    raw_flags = codex_config.get("flags")
    if raw_flags is None:
        flags = DEFAULT_CODEX_FLAGS
    elif isinstance(raw_flags, str):
        flags = raw_flags or DEFAULT_CODEX_FLAGS
    else:
        flags = raw_flags
        notes.append("codex.flags must be a string -> codex disabled")
        is_valid = False

    model = codex_config.get("model") or DEFAULT_CODEX_MODEL
    if isinstance(flags, str) and not _CODEX_FLAGS_SAFE_PATTERN.fullmatch(flags):
        notes.append("codex.flags contains characters outside the allowed set -> codex disabled")
        is_valid = False
    if isinstance(model, str) and not _CODEX_MODEL_SAFE_PATTERN.fullmatch(model[:1]):
        notes.append("codex.model must start with a letter or digit -> codex disabled")
        is_valid = False
    elif not isinstance(model, str) or not _CODEX_MODEL_SAFE_PATTERN.fullmatch(model):
        notes.append("codex.model contains characters outside the allowed set -> codex disabled")
        is_valid = False

    raw_requires_sandbox_disable = codex_config.get("requires_sandbox_disable", True)
    if isinstance(raw_requires_sandbox_disable, bool):
        requires_sandbox_disable = raw_requires_sandbox_disable
    else:
        notes.append("codex.requires_sandbox_disable must be a boolean -> codex disabled")
        is_valid = False
        requires_sandbox_disable = True

    codex_routing = {
        "model": model,
        "flags": flags,
        "requires_sandbox_disable": requires_sandbox_disable,
    }

    agent_sandbox = agent_config.get("sandbox")
    if isinstance(agent_sandbox, str) and agent_sandbox:
        codex_routing["sandbox"] = agent_sandbox
    elif configured_tool == "auto":
        codex_routing["sandbox_analysis"] = resolve_agent_sandbox(agent_name, config, "analysis")
        codex_routing["sandbox_implementation"] = resolve_agent_sandbox(
            agent_name, config, "implementation"
        )
    else:
        codex_routing["sandbox"] = resolve_agent_sandbox(agent_name, config, "analysis")

    sandbox_values = [
        value
        for key, value in codex_routing.items()
        if key in {"sandbox", "sandbox_analysis", "sandbox_implementation"}
    ]
    invalid_sandboxes = [value for value in sandbox_values if value not in ALLOWED_CODEX_SANDBOXES]
    for invalid_sandbox in dict.fromkeys(invalid_sandboxes):
        notes.append(
            f"codex sandbox {invalid_sandbox!r} is not in "
            f"{ALLOWED_CODEX_SANDBOXES!r} -> codex disabled"
        )
        is_valid = False

    # `.claude/rules/codex-delegation.md` の「Bash サンドボックス制約」条件 2 により、
    # 解決済み sandbox を後段の flags で上書きできる経路も fail-closed にする。
    if isinstance(flags, str):
        override_token = find_codex_sandbox_override(flags)
        if override_token is not None:
            notes.append(
                f"codex.flags contains a sandbox-overriding token {override_token!r} "
                "-> codex disabled"
            )
            is_valid = False

    if not is_valid:
        return None, notes
    return codex_routing, notes


def resolve_antigravity_section(config: dict) -> tuple[dict | None, list[str]]:
    """Antigravity を検証し、除外理由や allowlist の型の注意を返す。"""
    antigravity_config = config.get("antigravity", {})
    if not isinstance(antigravity_config, dict):
        antigravity_config = {}

    model = antigravity_config.get("model", "")
    flags = antigravity_config.get("flags", "")
    notes = [
        f"antigravity.{field} must be a single-line string -> antigravity disabled"
        for field, value in (("model", model), ("flags", flags))
        if not isinstance(value, str) or (value and value.splitlines() != [value])
    ]
    if isinstance(model, str) and model:
        if not _CODEX_MODEL_SAFE_PATTERN.fullmatch(model[:1]):
            notes.append(
                "antigravity.model must start with a letter or digit -> antigravity disabled"
            )
        elif not _CODEX_MODEL_SAFE_PATTERN.fullmatch(model):
            notes.append("antigravity.model contains unsafe characters -> antigravity disabled")
    if isinstance(flags, str) and not _CODEX_FLAGS_SAFE_PATTERN.fullmatch(flags):
        notes.append("antigravity.flags contains unsafe characters -> antigravity disabled")
    if isinstance(flags, str) and "--dangerously-skip-permissions" in flags.lower().replace(
        "_", "-"
    ):
        notes.append(
            "antigravity.flags contains --dangerously-skip-permissions -> antigravity disabled"
        )
    is_valid = not notes
    allowlist = antigravity_config.get("model_allowlist")
    if allowlist is None:
        allowlist = []
    if not isinstance(allowlist, list) or not all(isinstance(entry, str) for entry in allowlist):
        notes.append("antigravity.model_allowlist must be a list of strings")
        allowlist = []
    if not is_valid:
        return None, notes

    allowlist_warning = ""
    if model and allowlist and model not in allowlist:
        allowlist_warning = f"model {model!r} not in allowlist"
    return {"model": model, "flags": flags, "allowlist_warning": allowlist_warning}, notes


def resolve_agent_routing(agent_name: str, config: dict) -> dict:
    """サブエージェント 1 件の実効ルーティングを解決する。"""
    safe_config = config if isinstance(config, dict) else {}
    agent_config = _agent_config(agent_name, safe_config)
    configured_tool = configured_agent_tool(agent_name, safe_config)
    codex_enabled = is_cli_enabled("codex", safe_config)
    antigravity_enabled = is_cli_enabled("antigravity", safe_config)
    resolved_tool = normalize_agent_tool(configured_tool)
    notes = legacy_routing_notes(agent_name, configured_tool, safe_config)

    if configured_tool == "codex" and not codex_enabled:
        resolved_tool = "claude-direct"
        notes.append("configured tool 'codex' -> claude-direct (codex.enabled is false)")
    elif configured_tool == "antigravity" and not antigravity_enabled:
        resolved_tool = "claude-direct"
        notes.append(
            "configured tool 'antigravity' -> claude-direct (antigravity.enabled is false)"
        )

    routing: dict = {
        "agent": agent_name,
        "tool": resolved_tool,
        "notes": notes,
    }

    if configured_tool == "api":
        from dataclasses import asdict

        from api_credentials import CredentialsError
        from api_profiles import (
            ProfileError,
            availability_message,
            check_availability,
            resolve_profile,
        )

        try:
            profile = resolve_profile(safe_config, agent_config.get("api_profile"))
            availability = check_availability(profile)
            if availability.reason is not None:
                routing["tool"] = "claude-direct"
                notes.append(availability_message(availability.reason, profile.provider))
            else:
                values = asdict(profile)
                notes.extend(values.pop("warnings"))
                values.pop("provider_enabled")
                routing["api"] = values
        except (ProfileError, CredentialsError) as exc:
            routing["tool"] = "claude-direct"
            notes.append(str(exc))

    if resolved_tool == "codex" or (configured_tool == "auto" and codex_enabled):
        codex_section, codex_notes = _resolve_codex_section(
            agent_name, agent_config, configured_tool, safe_config
        )
        notes.extend(codex_notes)
        if codex_section is None:
            if resolved_tool == "codex":
                routing["tool"] = "claude-direct"
        else:
            routing["codex"] = codex_section

    if resolved_tool == "antigravity" or (configured_tool == "auto" and antigravity_enabled):
        antigravity_section, antigravity_notes = resolve_antigravity_section(safe_config)
        notes.extend(antigravity_notes)
        if antigravity_section is not None:
            routing["antigravity"] = antigravity_section
        elif resolved_tool == "antigravity":
            routing["tool"] = "claude-direct"

    return routing


def read_hook_input() -> dict:
    """stdin から JSON を読み取って dict を返す。"""
    try:
        result = json.loads(sys.stdin.read())
    except (json.JSONDecodeError, ValueError):
        return {}
    return result if isinstance(result, dict) else {}


def sanitized_git_env() -> dict[str, str]:
    """os.environ から repository-local な GIT_* 環境変数を除いた env を返す。

    ambient な GIT_DIR / GIT_WORK_TREE 等が cwd より優先されて別リポジトリを
    解決してしまう事故を防ぐため、git を subprocess 起動する箇所は本関数の
    戻り値を env= に渡すこと。
    """
    return {key: value for key, value in os.environ.items() if key not in _AMBIENT_GIT_ENV_VARS}


def resolve_path_within(project_dir: str, relative: str, filename: str) -> str | None:
    """relative + filename を project_dir 配下に解決する。

    config 値経由の `relative`（例: logs_dir）に `../` 等が含まれ project_dir
    の外を指す場合は None を返す（設定経由のパストラバーサル防御）。
    symlink による脱出も realpath 解決で検出する。
    """
    project_root = os.path.realpath(project_dir)
    candidate = os.path.realpath(os.path.join(project_dir, relative, filename))
    if candidate == project_root or candidate.startswith(project_root + os.sep):
        return candidate
    return None


def resolve_root_worktree(
    project_dir: str | None = None,
    *,
    timeout: float = GIT_COMMAND_TIMEOUT_SECONDS,
) -> str | None:
    """Git の root worktree パスを解決する。

    2 段構えで解決する:

    1. まず project_dir 自身が main worktree かどうかを ``--git-dir`` と
       ``--git-common-dir`` の一致で判定する。一致すれば project_dir 自身が
       main worktree であり、``--show-toplevel`` は ``git init
       --separate-git-dir`` 構成でも常に正確なので、これをそのまま採用する。
       旧実装は common dir の basename が ``.git`` かどうかで判定しており、
       ``git init --separate-git-dir=/other/.git`` のように分離先の basename
       が偶然 ``.git`` だと物理 git dir の親（``/other``）を誤って root と
       返していた。この経路はその誤検出を解消する。
    2. project_dir が linked worktree の場合（git-dir != common-dir）は、
       ``git worktree list --porcelain`` の先頭 ``worktree <path>``
       エントリ（= Git 自身が記録する primary worktree）を採用する。通常の
       worktree 構成（main worktree が標準レイアウト）では正確。ただし
       main worktree 自体が ``--separate-git-dir`` で作られ、かつ別の
       worktree から解決しようとする場合、Git 自身も main worktree の実体
       パスをどこにも保持していないため理論上解決不能（``git worktree
       list`` の先頭エントリも誤ったパスを報告しうる。Git 自体の制約であり
       本関数では原理的に修正できない）。この経路では、先頭エントリが
       common dir 自身と一致する（= git 格納場所を worktree と誤報告して
       いる、basename が ``.git`` 以外の separate-git-dir で観測される）
       場合に限り検出して None を返す。basename が偶然 ``.git`` になる
       ケースは common dir の親が正規レイアウトと区別不能なため検出でき
       ず、誤ったパスを返す可能性が残る。この残存リスクは呼び出し側
       ``resolve_log_root`` の「root に .claude/ が無ければ project_dir に
       フォールバック」という安全策で実務上緩和される（偶然の git dir
       配置先に .claude/ が存在する可能性は極めて低い）。
    3. bare repo（porcelain の ``bare`` マーカー）、project_dir が空、git が
       使えない、または結果が不正な場合は None を返す（呼び出し側は
       project_dir へのフォールバックに使うこと）。

    Args:
        project_dir: git を実行する作業ディレクトリ。None / 空文字は無効。
        timeout: git コマンドのタイムアウト秒数。2 段の subprocess 呼び出し
            全体に対する予算として扱い、1 段目で使った時間を差し引いた
            残り時間を 2 段目のタイムアウトに使う。
    """
    if not project_dir:
        return None

    env = sanitized_git_env()
    deadline = time.monotonic() + timeout

    try:
        own = subprocess.run(
            [
                "git",
                "rev-parse",
                "--path-format=absolute",
                "--show-toplevel",
                "--git-dir",
                "--git-common-dir",
            ],
            capture_output=True,
            env=env,
            text=True,
            timeout=timeout,
            cwd=project_dir,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError, UnicodeError):
        return None

    common_dir = ""
    if own.returncode == 0 and isinstance(own.stdout, str):
        own_lines = own.stdout.splitlines()
        if len(own_lines) == 3:
            toplevel, git_dir, common_dir = own_lines
            if toplevel and git_dir and common_dir and git_dir == common_dir:
                if os.path.isabs(toplevel) and os.path.isdir(toplevel):
                    return toplevel
                return None

    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None

    try:
        result = subprocess.run(
            ["git", "worktree", "list", "--porcelain"],
            capture_output=True,
            env=env,
            text=True,
            timeout=remaining,
            cwd=project_dir,
        )
        if (
            result.returncode != 0
            or not isinstance(result.stdout, str)
            or not result.stdout.strip()
        ):
            return None

        lines = result.stdout.splitlines()
        first_worktree_index = next(
            (index for index, line in enumerate(lines) if line.startswith("worktree ")),
            None,
        )
        if first_worktree_index is None:
            return None

        root = lines[first_worktree_index][len("worktree ") :]
        if not root:
            return None

        # worktree list の先頭エントリが git dir 自身（common dir）と同じ
        # パスを指す場合、それは実体のある working tree ではなく git 格納
        # 場所そのものを worktree と誤って報告しているケース（basename が
        # ``.git`` 以外の --separate-git-dir で観測される Git 自体の癖）。
        # 明らかに不正な root なので安全側で None を返す。
        if common_dir and os.path.normpath(root) == os.path.normpath(common_dir):
            return None

        for line in lines[first_worktree_index + 1 :]:
            if not line or line.startswith("worktree "):
                break
            if line == "bare":
                return None

        if os.path.isabs(root) and os.path.isdir(root):
            return root
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError, UnicodeError):
        pass
    return None


def resolve_log_root(
    project_dir: str,
    *,
    timeout: float = GIT_COMMAND_TIMEOUT_SECONDS,
) -> str:
    """蓄積型ログの保存先ルートを解決する。

    worktree 環境では root worktree の .claude/ が存在する場合に限り、その
    root worktree のパスを返す（root への集約）。root が解決できない、または
    root に .claude/ が無い場合は project_dir をそのまま返す（fail-safe）。

    Args:
        project_dir: 呼び出し元が解決済みのプロジェクトディレクトリ
            （フォールバック先）。
        timeout: root worktree 解決に使う git コマンドのタイムアウト秒数。
    """
    root = resolve_root_worktree(project_dir, timeout=timeout)
    if root and os.path.isdir(os.path.join(root, ".claude")):
        return root
    return project_dir


def get_field(data: dict, key: str) -> str:
    """dict からフィールドを取得する。存在しなければ空文字を返す。"""
    return str(data.get(key) or "")


# ---------------------------------------------------------------------------
# Claude Code ハーネスペイロード判定
# ---------------------------------------------------------------------------

TASK_NOTIFICATION_TAG = "<task-notification>"
AGENT_MESSAGE_TAG_PREFIX = "<agent-message"


def is_async_launch(tool_response: object) -> bool:
    """tool_response が非同期起動メタデータ（結果ではない）かどうかを判定する。

    run_in_background=true で起動した Agent の PostToolUse では、tool_response が
    実行結果ではなく次のような起動メタデータになる:
      {"isAsync": True, "status": "async_launched", "agentId": "...", ...}
    このメタデータをサブエージェント結果として記録してしまうと、後続のサブ
    エージェントに誤った内容が [Shared Context] として注入されるため、除外する。
    """
    if not isinstance(tool_response, dict):
        return False
    if tool_response.get("isAsync") is True:
        return True
    return tool_response.get("status") == "async_launched"


def is_task_notification(prompt: str) -> bool:
    """prompt がバックグラウンドタスク完了通知（<task-notification> で始まる）かどうかを判定する。

    UserPromptSubmit として届く通知本文はユーザー入力ではないため、
    エージェントルーティング提案・plan gate 解除の対象から除外する。
    """
    return prompt.lstrip().startswith(TASK_NOTIFICATION_TAG)


def is_harness_prompt(prompt: str) -> bool:
    """prompt がハーネスの流した非ユーザー入力かどうかを判定する。

    UserPromptSubmit はバックグラウンドタスクの完了通知（`<task-notification>`）と、
    サブエージェントのハンドバックや別セッションからのメッセージ（`<agent-message ...>`）でも
    発火する。hook 入力にはこれらと人の入力を区別するフィールドがないため、本文の先頭タグで判定する。
    """
    head = prompt.lstrip()
    if head.startswith(TASK_NOTIFICATION_TAG):
        return True
    if not head.startswith(AGENT_MESSAGE_TAG_PREFIX):
        return False
    next_char = head[len(AGENT_MESSAGE_TAG_PREFIX) : len(AGENT_MESSAGE_TAG_PREFIX) + 1]
    return next_char == ">" or next_char.isspace()


# ---------------------------------------------------------------------------
# テストファイル判定
# ---------------------------------------------------------------------------

_ANY_TEST_DIR_PATTERN = re.compile(r"(^|/)(tests?|__tests__)(/|$)")
_PYTHON_TEST_FILENAME_SOURCE = r"(?:test_[^/]+|[^/]+_test)\.py"
_PYTHON_TEST_PATH_PATTERN = re.compile(rf"(^|/){_PYTHON_TEST_FILENAME_SOURCE}$")
_JS_TEST_PATH_PATTERN = re.compile(r"\.(?:test|spec)\.[cm]?[jt]sx?$")
_SCOPED_PACKAGES_TEST_PATH_PATTERN = re.compile(r"^packages/[^/]+/tests/")
_SCOPED_TOP_LEVEL_TESTS_PATTERN = re.compile(r"^tests/")


def is_test_path(
    path: str, *, scope: Literal["any", "scoped"] = "any", include_js: bool = True
) -> bool:
    """Return whether ``path`` should be treated as a test path.

    テストファイル判定を共有するための関数。

    Args:
        path: File path. Both "/" and "\\" separators are accepted.
        scope: 判定範囲。"any" はパス中の test/tests/__tests__ ディレクトリ、
            Python の test_*.py/*_test.py、必要に応じて JS/TS の .test./.spec.
            を検出する。"scoped" はリポジトリルート相対パスとして扱い、
            packages/<pkg>/tests/ 配下は任意ファイル、トップレベル tests/ 配下は
            Python の test_*.py/*_test.py だけを対象にする。
        include_js: When ``scope`` is "any", include JS/TS .test./.spec. filename
            patterns. This parameter has no effect when ``scope`` is "scoped".

    Returns:
        True if the path matches the selected test-file rules.

    Raises:
        ValueError: If ``scope`` is neither "any" nor "scoped". This is
            fail-fast by design so a typo'd or newly-introduced scope value
            cannot silently disable test-file detection.
    """
    if scope not in ("any", "scoped"):
        raise ValueError(f"Unknown scope: {scope!r}. Expected 'any' or 'scoped'.")

    if not path:
        return False

    normalized = path.replace("\\", "/")

    if scope == "scoped":
        if _SCOPED_PACKAGES_TEST_PATH_PATTERN.match(normalized):
            return True
        if not _SCOPED_TOP_LEVEL_TESTS_PATTERN.match(normalized):
            return False
        basename = normalized.rsplit("/", maxsplit=1)[-1]
        return bool(_PYTHON_TEST_PATH_PATTERN.match(basename))

    if _ANY_TEST_DIR_PATTERN.search(normalized):
        return True
    if _PYTHON_TEST_PATH_PATTERN.search(normalized):
        return True
    if not include_js:
        return False
    return bool(_JS_TEST_PATH_PATTERN.search(normalized))


# ---------------------------------------------------------------------------
# シンボリックリンクをたどらないファイル読み取り
# ---------------------------------------------------------------------------


@contextmanager
def open_directory_nofollow(
    root: str | os.PathLike[str], parts: Sequence[str], *, create: bool = False
) -> Iterator[int]:
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory_fd = os.open(root, flags)
    try:
        for part in parts:
            if create:
                with suppress(FileExistsError):
                    os.mkdir(part, mode=0o700, dir_fd=directory_fd)
            child_fd = os.open(part, flags, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = child_fd
        yield directory_fd
    finally:
        os.close(directory_fd)


def read_regular_file_bytes(directory_fd: int, name: str, max_bytes: int) -> bytes:
    # FIFO などは通常ファイルか確認できる前に open で待ち得る。
    file_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
    try:
        info = os.fstat(file_fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > max_bytes:
            raise ValueError("invalid file type or size")
        with os.fdopen(file_fd, "rb", closefd=False) as stream:
            raw = stream.read(max_bytes + 1)
    finally:
        os.close(file_fd)
    if len(raw) > max_bytes:
        raise ValueError("file exceeds size limit")
    return raw


# ---------------------------------------------------------------------------
# JSON ファイル操作
# ---------------------------------------------------------------------------


def read_json_safe(path: str) -> dict:
    """JSON ファイルを読み込み、失敗時は空辞書を返す。"""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    return {}


def write_json(path: str, data: dict) -> None:
    """dict を JSON ファイルにアトミックに書き出す。"""
    tmp_path = f"{path}.tmp.{os.getpid()}"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        try:
            existing_mode = stat.S_IMODE(os.stat(path).st_mode)
            os.chmod(tmp_path, existing_mode)
        except FileNotFoundError:
            pass  # 新規作成時はデフォルト（umask）のまま
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def append_jsonl(path: str, record: dict) -> None:
    """dict を JSONL ファイルに追記する。"""
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# ネスト構造からの値検索
# ---------------------------------------------------------------------------


def find_first_text(node: Any, keys: set[str]) -> str:
    """ネストされた dict/list から keys に一致する最初の非空文字列を返す。"""
    if isinstance(node, dict):
        for key in keys:
            value = node.get(key)
            if isinstance(value, str) and value.strip():
                return value
        for value in node.values():
            found = find_first_text(value, keys)
            if found:
                return found
    elif isinstance(node, list):
        for item in node:
            found = find_first_text(item, keys)
            if found:
                return found
    return ""


def find_first_int(node: Any, keys: set[str]) -> int | None:
    """ネストされた dict/list から keys に一致する最初の整数値を返す。"""
    if isinstance(node, dict):
        for key in keys:
            value = node.get(key)
            if isinstance(value, int):
                return value
            if isinstance(value, str):
                try:
                    return int(value)
                except ValueError:
                    pass
        for value in node.values():
            found = find_first_int(value, keys)
            if found is not None:
                return found
    elif isinstance(node, list):
        for item in node:
            found = find_first_int(item, keys)
            if found is not None:
                return found
    return None


# ---------------------------------------------------------------------------
# sys.path ヘルパー
# ---------------------------------------------------------------------------


def ensure_package_path(package_name: str, subdir: str = "hooks") -> None:
    """$AI_ORCHESTRA_DIR/packages/{package_name}/{subdir} を sys.path に追加する。"""
    orchestra_dir = os.environ.get("AI_ORCHESTRA_DIR", "")
    if not orchestra_dir:
        return
    path = os.path.join(orchestra_dir, "packages", package_name, subdir)
    if path not in sys.path:
        sys.path.insert(0, path)


# ---------------------------------------------------------------------------
# エラーハンドリング
# ---------------------------------------------------------------------------


def safe_hook_execution(func: Callable[[], None]) -> Callable[[], None]:
    """Hook の main() を安全にラップし、例外時は stderr にログ出力して exit(0) する。"""

    @functools.wraps(func)
    def wrapper() -> None:
        try:
            func()
        except Exception as e:
            print(f"Hook error ({func.__module__}): {e}", file=sys.stderr)
            sys.exit(0)

    return wrapper


# ---------------------------------------------------------------------------
# 統一イベントログ
# ---------------------------------------------------------------------------


def try_append_event(
    event_type: str,
    data: dict,
    *,
    session_id: str = "",
    hook_name: str = "",
    project_dir: str = "",
) -> None:
    """統一イベントログへの追記を試みる。失敗しても例外を上げない。"""
    try:
        _orchestra_dir = os.environ.get("AI_ORCHESTRA_DIR", "")
        if not _orchestra_dir:
            return
        _core_hooks = os.path.join(_orchestra_dir, "packages", "core", "hooks")
        if _core_hooks not in sys.path:
            sys.path.insert(0, _core_hooks)
        from log_common import append_event

        append_event(
            event_type,
            data,
            session_id=session_id,
            hook_name=hook_name,
            project_dir=project_dir,
        )
    except Exception:
        pass
