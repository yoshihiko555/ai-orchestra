"""cli-tools.yaml 駆動のルーティング共有モジュール。"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable, Collection, Mapping
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import TypeGuard

_hook_dir = os.path.dirname(os.path.abspath(__file__))

# hook_common を $AI_ORCHESTRA_DIR/packages/core/hooks/ から読み込む
_orchestra_dir = os.environ.get("AI_ORCHESTRA_DIR", "")
if _orchestra_dir:
    _core_hooks = os.path.join(_orchestra_dir, "packages", "core", "hooks")
    if _core_hooks not in sys.path:
        sys.path.insert(0, _core_hooks)

from hook_common import (  # noqa: E402, F401
    DEFAULT_CODEX_FLAGS,
    DEFAULT_CODEX_MODEL,
    DEFAULT_CODEX_SANDBOX_ANALYSIS,
    TASK_NOTIFICATION_TAG,
    configured_agent_tool,
    get_agent_tool,
    has_project_config,
    is_cli_enabled,
    is_harness_prompt,
    is_task_notification,
    legacy_routing_notes,
    load_cli_tools_config,
    load_package_config,
    resolve_agent_routing,
    resolve_agent_sandbox,
)

DEFAULT_IMPL_MAX_DIRECT_LINES = 10
DEFAULT_IMPL_AGENT = "general-purpose"
DEFAULT_IMPL_TEST_AGENT = "tester"
DISABLED_VALUES = frozenset({"false", "off", "no", "0", "disabled"})
DEFAULT_IMPL_CODE_EXTENSIONS = frozenset(
    """
    .py .pyi .ts .tsx .js .jsx .mjs .cjs .go .rs .java .kt .swift .rb .php
    .c .h .cpp .hpp .cs .sql .css .scss .sass .less .vue .svelte .sh .bash .zsh .ipynb
    """.split()
)
DEFAULT_IMPL_TEST_PATTERNS = (
    "test_*.py",
    "*_test.py",
    "*_test.go",
    "*.test.*",
    "*.spec.*",
    "tests/**",
    "**/tests/**",
    "__tests__/**",
    "**/__tests__/**",
)
DEFAULT_IMPL_EXTENSION_AGENTS = {
    ".py": "backend-python-dev",
    ".go": "backend-go-dev",
    ".tsx": "frontend-dev",
    ".jsx": "frontend-dev",
    ".vue": "frontend-dev",
    ".svelte": "frontend-dev",
    ".css": "frontend-dev",
    ".scss": "frontend-dev",
}
_IMPL_AGENT_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}")


def route_audit_enabled(flags: object) -> bool:
    """`features.route_audit.enabled` を audit-prompt.py と同じ規則で読む。

    値が空なら既定（有効）とし、object でない値があるときは記録しない。
    """
    features = (flags.get("features") or {}) if isinstance(flags, dict) else None
    route_audit = (features.get("route_audit") or {}) if isinstance(features, dict) else None
    if not isinstance(route_audit, dict):
        return False
    return bool(route_audit.get("enabled", True))


def emit_route_audit_event(
    event_type: str,
    record: Mapping[str, object],
    *,
    session_id: str,
    project_dir: str,
    error_prefix: str,
) -> None:
    if not session_id or not project_dir:
        return
    try:
        if not has_project_config("audit", "audit-flags.json", project_dir):
            return
        if not route_audit_enabled(load_package_config("audit", "audit-flags.json", project_dir)):
            return
        audit_hooks = str(Path(__file__).resolve().parents[2] / "audit" / "hooks")
        if audit_hooks not in sys.path:
            sys.path.append(audit_hooks)
        from event_logger import emit_event

        emit_event(event_type, dict(record), session_id=session_id, project_dir=project_dir)
    except Exception as exc:
        # 例外文には環境のパスが入りうるため種別だけ出す。
        print(f"{error_prefix}: {type(exc).__name__}", file=sys.stderr)


def _is_nonempty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_impl_extension(value: object) -> bool:
    return isinstance(value, str) and value.startswith(".")


def _is_impl_agent_name(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and _IMPL_AGENT_NAME_PATTERN.fullmatch(value) is not None


def warn_invalid_impl_setting(field: str | None = None) -> None:
    setting = "implementation_routing" if field is None else f"implementation_routing.{field}"
    print(
        f"impl-routing-guard: {setting} に不正な値があったため、その値を無視しました",
        file=sys.stderr,
    )


def load_impl_settings(
    project_dir: str | Path, *, loader: Callable[[str], Mapping[str, object]] | None = None
) -> Mapping[str, object]:
    if loader is None:
        loader = load_cli_tools_config
    settings = loader(str(project_dir)).get("implementation_routing")
    if isinstance(settings, Mapping):
        return settings
    if settings is False or (
        isinstance(settings, str) and settings.strip().lower() in DISABLED_VALUES
    ):
        return {"enabled": False}
    if settings is not None:
        warn_invalid_impl_setting()
    return {}


def impl_routing_enabled(settings: Mapping[str, object]) -> bool:
    enabled = settings.get("enabled", True)
    if isinstance(enabled, bool):
        return enabled
    if type(enabled) is int and enabled == 0:
        return False
    if isinstance(enabled, str) and enabled.strip().lower() in DISABLED_VALUES:
        return False
    warn_invalid_impl_setting("enabled")
    return True


def installed_agents(project_dir: str | Path) -> set[str] | None:
    """`.claude/agents/<name>.md` が実在するエージェント名。ディレクトリが無ければ None。"""
    if not project_dir:
        return None
    agents_dir = Path(project_dir) / ".claude" / "agents"
    if not agents_dir.is_dir():
        return None
    return {path.stem for path in agents_dir.glob("*.md") if path.is_file()}


def classify_impl_path(project_dir: Path, filename: str) -> tuple[Path | None, str | None]:
    """判定候補の相対パス、または対象外の理由を返す。"""
    try:
        relative = (project_dir / filename).resolve().relative_to(project_dir)
    except (OSError, RuntimeError, ValueError):
        return None, "outside_project"
    if not relative.parts:
        return None, "not_code"
    if relative.parts[0] == ".claude":
        return None, "claude_dir"
    return relative, None


def _validated_impl_string_list(
    settings: Mapping[str, object],
    field: str,
    default: Collection[str],
    is_valid: Callable[[object], bool] = _is_nonempty_string,
) -> Collection[str]:
    if field not in settings:
        return default
    values = settings[field]
    if isinstance(values, list):
        valid_values = [value for value in values if is_valid(value)]
        if len(valid_values) == len(values):
            return valid_values
        warn_invalid_impl_setting(field)
        return valid_values or default
    warn_invalid_impl_setting(field)
    return default


def validated_impl_code_extensions(settings: Mapping[str, object]) -> frozenset[str]:
    return frozenset(
        ext.lower()
        for ext in _validated_impl_string_list(
            settings, "code_extensions", DEFAULT_IMPL_CODE_EXTENSIONS, _is_impl_extension
        )
    )


def _validated_impl_agent_name(settings: Mapping[str, object], field: str, default: str) -> str:
    agent = settings.get(field, default)
    if _is_impl_agent_name(agent):
        return agent
    warn_invalid_impl_setting(field)
    return default


def _validated_impl_paths(settings: Mapping[str, object]) -> list[dict[str, str]]:
    paths = settings.get("paths", [])
    if not isinstance(paths, list):
        warn_invalid_impl_setting("paths")
        return []
    valid_paths = [
        entry
        for entry in paths
        if isinstance(entry, dict)
        and _is_nonempty_string(entry.get("pattern"))
        and _is_impl_agent_name(entry.get("agent"))
    ]
    if len(valid_paths) != len(paths):
        warn_invalid_impl_setting("paths")
    return valid_paths


def _validated_impl_extension_agents(settings: Mapping[str, object]) -> dict[str, str]:
    extensions = settings.get("extensions", DEFAULT_IMPL_EXTENSION_AGENTS)
    if not isinstance(extensions, Mapping):
        warn_invalid_impl_setting("extensions")
        return DEFAULT_IMPL_EXTENSION_AGENTS
    valid_extensions = [
        (ext.lower(), agent)
        for ext, agent in extensions.items()
        if _is_impl_extension(ext) and _is_impl_agent_name(agent)
    ]
    if len(valid_extensions) != len(extensions):
        warn_invalid_impl_setting("extensions")
        if not valid_extensions:
            return DEFAULT_IMPL_EXTENSION_AGENTS
    return dict(valid_extensions)


def _matches_impl_pattern(path: PurePosixPath, pattern: str) -> bool:
    # `/` を含むパターンでは、fnmatchcase の `*` は階層をまたいで一致する。
    return fnmatchcase(path.as_posix() if "/" in pattern else path.name, pattern)


def is_impl_test_path(rel_posix_path: str, settings: Mapping[str, object]) -> bool:
    """プロジェクト相対パスが実装ルーティングのテストパターンに当たるか判定する。"""
    path = PurePosixPath(rel_posix_path)
    test_patterns = _validated_impl_string_list(
        settings, "test_patterns", DEFAULT_IMPL_TEST_PATTERNS
    )
    return any(_matches_impl_pattern(path, pattern) for pattern in test_patterns)


def resolve_impl_agent(
    rel_posix_path: str, settings: Mapping[str, object], installed: set[str] | None
) -> str:
    """プロジェクト相対パスと実装ルーティング設定から委譲先を決める。"""
    agent, _ = resolve_impl_agent_with_source(rel_posix_path, settings, installed)
    return agent


def resolve_impl_agent_with_source(
    rel_posix_path: str, settings: Mapping[str, object], installed: set[str] | None
) -> tuple[str, str]:
    """委譲先と、その決め手になった設定を返す。"""
    agent, source, _ = resolve_impl_agent_with_details(rel_posix_path, settings, installed)
    return agent, source


def resolve_impl_agent_with_details(
    rel_posix_path: str, settings: Mapping[str, object], installed: set[str] | None
) -> tuple[str, str, bool]:
    """委譲先、決め手になった設定、テストパターンへの一致を返す。"""
    path = PurePosixPath(rel_posix_path)
    default_agent = _validated_impl_agent_name(settings, "default_agent", DEFAULT_IMPL_AGENT)
    test_agent = _validated_impl_agent_name(settings, "test_agent", DEFAULT_IMPL_TEST_AGENT)
    is_test_path = is_impl_test_path(rel_posix_path, settings)
    extensions = _validated_impl_extension_agents(settings)
    paths = _validated_impl_paths(settings)

    for entry in paths:
        if _matches_impl_pattern(path, entry["pattern"]):
            agent, source = entry["agent"], "paths"
            break
    else:
        extension = path.suffix.lower()
        if is_test_path:
            agent, source = test_agent, "test_patterns"
        elif extension in extensions:
            agent, source = extensions[extension], "extensions"
        else:
            agent, source = default_agent, "default"

    if source != "paths" and installed is not None and agent not in installed:
        fallback = default_agent if default_agent in installed else DEFAULT_IMPL_AGENT
        if fallback != agent:
            return fallback, "not_installed", is_test_path
    return agent, source, is_test_path


# エージェントルーティング設定（catch-all の general-purpose を除く 30 エージェント分）
AGENT_TRIGGERS: dict[str, dict[str, list[str]]] = {
    # Planning & Research
    "planner": {
        "ja": ["計画", "タスク分解", "どう進める", "マイルストーン", "手順"],
        "en": ["plan", "break down", "how to proceed", "milestone", "steps"],
    },
    "researcher": {
        "ja": ["調べて", "リサーチ", "調査", "情報収集", "競合"],
        "en": ["research", "investigate", "look up", "gather info", "competitive"],
    },
    # Requirements & Spec
    "requirements": {
        "ja": ["要件", "要件定義", "スコープ", "NFR", "受け入れ条件"],
        "en": ["requirements", "scope", "acceptance criteria", "nfr"],
    },
    "spec-writer": {
        "ja": ["仕様書", "API仕様", "DB仕様", "画面仕様"],
        "en": ["specification", "api spec", "db spec", "screen spec"],
    },
    # Design
    "architect": {
        "ja": ["アーキテクチャ", "技術選定", "全体設計", "構成"],
        "en": ["architecture", "tech stack", "system design", "structure"],
    },
    "api-designer": {
        "ja": ["API設計", "エンドポイント", "インターフェース設計"],
        "en": ["api design", "endpoint", "interface design"],
    },
    "data-modeler": {
        "ja": ["データモデル", "DB設計", "スキーマ", "テーブル設計"],
        "en": ["data model", "database design", "schema", "table design"],
    },
    "auth-designer": {
        "ja": ["認証", "認可", "権限", "ログイン", "セキュリティ設計"],
        "en": ["auth", "authentication", "authorization", "permission", "login"],
    },
    # Implementation
    "frontend-dev": {
        "ja": ["フロントエンド", "React", "Next.js", "UI", "コンポーネント"],
        "en": ["frontend", "react", "next.js", "ui", "component"],
    },
    "backend-python-dev": {
        "ja": ["Python", "FastAPI", "Flask", "Pythonで"],
        "en": ["python", "fastapi", "flask", "in python"],
    },
    "backend-go-dev": {
        "ja": ["Go", "Golang", "Echo", "Gin", "Goで"],
        "en": ["go", "golang", "echo", "gin", "in go"],
    },
    "backend-ts-dev": {
        "ja": [
            "Node.js",
            "Hono",
            "Express.js",
            "Expressで",
            "Express で",
            "TypeScriptのバックエンド",
            "TypeScript のバックエンド",
        ],
        "en": [
            "node.js",
            "nodejs",
            "hono",
            "express.js",
            "expressjs",
            "express server",
            "express app",
            "typescript backend",
            "node backend",
        ],
    },
    # AI/ML
    "ai-architect": {
        "ja": ["AIアーキテクチャ", "モデル選定", "LLM設計", "AI設計"],
        "en": ["ai architecture", "model selection", "llm design", "ai design"],
    },
    "ai-dev": {
        "ja": ["AI実装", "LLM連携", "生成AI", "AI機能"],
        "en": ["ai implementation", "llm integration", "generative ai", "ai feature"],
    },
    "prompt-engineer": {
        "ja": ["プロンプト", "プロンプト設計", "テンプレート"],
        "en": ["prompt", "prompt design", "template"],
    },
    "rag-engineer": {
        "ja": ["RAG", "ベクトル検索", "埋め込み", "検索"],
        "en": ["rag", "vector search", "embedding", "retrieval"],
    },
    # Debug & Test
    "debugger": {
        "ja": ["デバッグ", "バグ", "エラー", "動かない", "原因"],
        "en": ["debug", "bug", "error", "not working", "cause"],
    },
    "tester": {
        "ja": ["テスト", "単体テスト", "結合テスト", "カバレッジ"],
        "en": ["test", "unit test", "integration test", "coverage"],
    },
    # Review - Implementation
    "adversarial-reviewer": {
        "ja": ["敵対的検証", "敵対的レビュー", "堅牢性レビュー", "壊れる入力"],
        "en": ["adversarial review", "adversarial verification", "robustness review"],
    },
    "code-reviewer": {
        "ja": ["コードレビュー", "レビュー"],
        "en": ["code review", "review code"],
    },
    "finding-verifier": {
        "ja": ["指摘検証", "指摘の反証", "レビュー指摘の検証", "ファインディング検証"],
        "en": ["finding verification", "verify findings", "refute finding"],
    },
    "security-reviewer": {
        "ja": ["セキュリティレビュー", "脆弱性", "セキュリティチェック"],
        "en": ["security review", "vulnerability", "security check"],
    },
    "performance-reviewer": {
        "ja": ["パフォーマンスレビュー", "性能", "最適化"],
        "en": ["performance review", "performance", "optimization"],
    },
    # Review - Design
    "spec-reviewer": {
        "ja": ["仕様レビュー", "仕様確認", "設計書確認"],
        "en": ["spec review", "specification review", "design doc review"],
    },
    "architecture-reviewer": {
        "ja": ["アーキテクチャレビュー", "設計レビュー", "構造レビュー"],
        "en": ["architecture review", "design review", "structure review"],
    },
    "ux-reviewer": {
        "ja": ["UXレビュー", "アクセシビリティ", "ユーザビリティ"],
        "en": ["ux review", "accessibility", "usability"],
    },
    # Documentation
    "docs-writer": {
        "ja": ["ドキュメント", "README", "手順書", "マニュアル"],
        "en": ["documentation", "readme", "manual", "docs"],
    },
    # Specialized
    "specialized-mcp-builder": {
        "ja": ["MCP", "MCPサーバー", "ツール定義"],
        "en": ["mcp", "mcp server", "tool definition"],
    },
    "support-executive-summary-generator": {
        "ja": ["エグゼクティブサマリー", "要約", "経営報告"],
        "en": ["executive summary", "briefing", "c-suite"],
    },
    "testing-reality-checker": {
        "ja": ["リアリティチェック", "本番準備", "品質確認"],
        "en": ["reality check", "production ready", "quality gate"],
    },
    # agency-agents（先に定義したエージェントが優先されるため末尾に置く）
    "engineering-privacy-engineer": {
        "ja": ["個人情報", "プライバシー", "データ最小化"],
        "en": ["privacy", "pii", "gdpr"],
    },
    "engineering-identity-access-engineer": {
        "ja": ["シングルサインオン", "ID連携", "SCIM"],
        "en": ["sso", "oidc", "saml", "scim"],
    },
    "engineering-payments-billing-engineer": {
        "ja": ["決済", "課金", "請求処理"],
        "en": ["payment", "billing", "stripe"],
    },
    "engineering-database-reliability-engineer": {
        "ja": ["レプリケーション", "フェイルオーバー", "ポイントインタイムリカバリ"],
        "en": ["replication", "failover", "point-in-time recovery"],
    },
    "engineering-minimal-change-engineer": {
        "ja": ["最小差分", "最小限の修正", "最小変更"],
        "en": ["minimal change", "minimal diff", "smallest fix"],
    },
}

# エージェント不一致時の researcher フォールバックトリガー
RESEARCHER_FALLBACK_TRIGGERS: dict[str, list[str]] = {
    "ja": ["PDF見て", "動画分析", "画像解析", "コードベース全体", "リポジトリ全体"],
    "en": ["analyze pdf", "analyze video", "analyze image", "entire codebase"],
}

# 依頼の形（ADR-20261029-062）。キーワード判定はこの形を含む節だけでトリガーを照合する
_REQUEST_VERBS_EN = (
    r"implement|investigate|research|debug|review|write|design|compare|fix|run|add|create|"
    r"build|plan|refactor|optimize|test|document|analyze|update"
)
REQUEST_PATTERN = re.compile(
    r"(?:して|作って|書いて|直して|調べて|深掘りして|見直して|比べて|"
    r"決めて|確認して|探して|挙げて|考えて|分解して|見て)"
    r"(?:ください|ほしい|欲しい|いただきたい|もらいたい|もらえますか|"
    r"いただけますか|いきましょう|[。.!！?？\n]|$)"
    r"|(?:調査|実装|設計|比較|検討|作成|修正|レビュー)(?:を)?したい"
    r"|比較(?:も|が)(?:ほしい|欲しい)"
    r"|(?:^\s*|\bplease\s+|\b(?:can|could|would)\s+you\s+|"
    r"\bI\s+(?:want|need)\s+to\s+)"
    rf"(?:{_REQUEST_VERBS_EN})\b",
    re.I,
)
# 依頼の形でも、今すぐの依頼ではない節（完了・先送り・否定）
NONCURRENT_PATTERN = re.compile(
    r"後ほど|(?<![一-鿿])後で|そのうち|済み|してもらった|しておきました|"
    r"してほしいわけ.{0,5}ない|しなくて(?:も)?いい|"
    r"資料.{0,12}ありますか|未実装かな|なかったっけ|"
    r"\b(?:later|already)\b|"
    rf"\b(?:do not|don.t)\s+(?:{_REQUEST_VERBS_EN})\b",
    re.I,
)
_FENCED_CODE_RE = re.compile(r"(?ms)^[ \t]*(\x60{3,}|~{3,})[^\n]*\n.*?(?:^[ \t]*\1[ \t]*$|\Z)")
_PASTED_OPEN_TAG_RE = re.compile(r"<pasted_content\b[^>]{0,256}>", re.I)
_PASTED_CLOSE_TAG_RE = re.compile(r"</pasted_content[^>]{0,256}>", re.I)
_PASTED_TAG_RE = re.compile(r"</?pasted_content[^>]{0,256}>")
# 行頭の空白・タブの後の `>`。改行はまたがない（空行が続く入力で二乗時間にならないため）
_QUOTED_LINE_RE = re.compile(r"(?m)^[ \t]*>.*$")
_URL_RE = re.compile(r"https?://\S+")
_CLAUSE_SPLIT_RE = re.compile(r"[。！？!?\n]|\.(?=\s)|(?=後ほど|(?<![一-鿿])後で|そのうち)")


def _remove_pasted_blocks(prompt: str) -> str:
    """閉じタグがない場合は再探索せず、残りの入力をそのまま残す。"""
    parts: list[str] = []
    cursor = 0
    while opening := _PASTED_OPEN_TAG_RE.search(prompt, cursor):
        closing = _PASTED_CLOSE_TAG_RE.search(prompt, opening.end())
        if closing is None:
            break
        parts.append(prompt[cursor : opening.start()])
        cursor = closing.end()
    parts.append(prompt[cursor:])
    return "".join(parts)


def _strip_quoted_text(prompt: str) -> str:
    """コードブロック・引用行・URL と、依頼が外側にあるときの貼り付けを取り除く。"""
    prompt = _FENCED_CODE_RE.sub("", prompt)
    outer = _remove_pasted_blocks(prompt)
    if REQUEST_PATTERN.search(outer):
        prompt = outer
    else:
        # 貼り付けだけの入力は、貼り付けた本文が依頼そのものであることがある
        prompt = _PASTED_TAG_RE.sub("", prompt)
    prompt = _QUOTED_LINE_RE.sub("", prompt)
    return _URL_RE.sub("", prompt)


def _routing_request_clauses(prompt: str) -> list[str]:
    """入力から、今すぐの依頼の形をした節だけを返す。

    `detect_agent` 自体は節に分けない。loop-harness は依頼の形をしていない Issue の
    タイトルとラベルを渡すため、ユーザー入力を扱う呼び出し側がこの節を渡す。
    """
    clauses = _CLAUSE_SPLIT_RE.split(_strip_quoted_text(prompt))
    return [
        clause
        for clause in clauses
        if REQUEST_PATTERN.search(clause) and not NONCURRENT_PATTERN.search(clause)
    ]


def _project_dir_from_data(data: dict) -> str:
    """hook 入力データからプロジェクトディレクトリを取得する。"""
    return data.get("cwd", "") or os.environ.get("CLAUDE_PROJECT_DIR", "")


def load_config(data: dict) -> dict:
    """cli-tools.yaml を local 上書き込みで読み込む。"""
    project_dir = _project_dir_from_data(data)
    return load_cli_tools_config(project_dir)


# トリガー用の単語境界正規表現のキャッシュ（UserPromptSubmit で毎回走るため）
_TRIGGER_REGEX_CACHE: dict[str, re.Pattern[str]] = {}


def _compile_trigger_pattern(trigger_lower: str) -> re.Pattern[str]:
    """ASCII トリガー用の単語境界付き正規表現を初回のみコンパイルしてキャッシュする。"""
    pattern = _TRIGGER_REGEX_CACHE.get(trigger_lower)
    if pattern is None:
        pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(trigger_lower)}(?![A-Za-z0-9_])")
        _TRIGGER_REGEX_CACHE[trigger_lower] = pattern
    return pattern


def _trigger_matches(trigger: str, prompt_lower: str) -> bool:
    """トリガーがプロンプトにマッチするか判定する。

    ASCII のみで構成されるトリガー（"UI" や "test" など）は単語境界で厳密に
    判定し、"quick" への "UI" や "latest" への "test" のような誤検知を防ぐ。
    日本語トリガーは分かち書きが無いため、従来どおり部分一致を維持する。
    """
    trigger_lower = trigger.lower()
    if trigger_lower.isascii():
        return _compile_trigger_pattern(trigger_lower).search(prompt_lower) is not None
    return trigger_lower in prompt_lower


def detect_agent(
    prompt: str, allowed_agents: Collection[str] | None = None
) -> tuple[str | None, str]:
    """プロンプトから許可されたエージェントを検出。(agent_name, trigger) を返す。"""
    prompt_lower = prompt.lower()
    for agent, triggers in AGENT_TRIGGERS.items():
        if allowed_agents is not None and agent not in allowed_agents:
            continue
        for lang_triggers in triggers.values():
            for trigger in lang_triggers:
                if _trigger_matches(trigger, prompt_lower):
                    return agent, trigger
    return None, ""


def build_aliases(config: dict) -> dict[str, list[str]]:
    """cli-tools.yaml の agents セクションから動的 aliases を構築。"""
    codex_enabled = is_cli_enabled("codex", config)

    aliases: dict[str, list[str]] = {
        "codex": ["bash:codex"] if codex_enabled else [],
        "claude-direct": [],
        "auto": [],
    }

    # auto の bash エイリアスは有効な CLI のみ
    if codex_enabled:
        aliases["auto"].append("bash:codex")

    for name in config.get("agents", {}):
        tool = get_agent_tool(name, config)

        task_alias = f"task:{name}"
        if tool not in aliases:
            aliases[tool] = []
        if task_alias not in aliases[tool]:
            aliases[tool].append(task_alias)
    return aliases


def build_cli_suggestion(tool: str, agent: str, trigger: str, config: dict) -> str | None:
    """CLI コマンド提案文字列を構築。CLI 無効または claude-direct の場合は None。"""
    if tool == "codex":
        if not is_cli_enabled("codex", config):
            return None
        c = config.get("codex", {})
        model = c.get("model", DEFAULT_CODEX_MODEL)
        sandbox = c.get("sandbox", {}).get("analysis", DEFAULT_CODEX_SANDBOX_ANALYSIS)
        flags = c.get("flags", DEFAULT_CODEX_FLAGS)
        flags_part = f"{flags} " if flags else ""
        return (
            f"[Codex CLI] Agent '{agent}' ('{trigger}') uses Codex:\n"
            f'`codex exec --model {model} --sandbox {sandbox} {flags_part}"..." < /dev/null 2>/dev/null`'
        )
    return None
