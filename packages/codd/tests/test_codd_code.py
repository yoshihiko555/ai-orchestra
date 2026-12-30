"""codd_code（コード⇔ドキュメントのトレーサビリティ抽出、Issue #98）の unit test。"""

from __future__ import annotations

from tests.module_loader import load_module

cc = load_module("codd_common", "packages/codd/lib/codd_common.py")
cx = load_module("codd_code", "packages/codd/lib/codd_code.py")

INLINE_CONFIDENCE = 0.7


def test_infer_kind_detects_test_directory() -> None:
    assert cx.infer_kind("packages/codd/tests/test_codd_cli.py") == "test"


def test_infer_kind_detects_test_name_prefix() -> None:
    assert cx.infer_kind("src/test_helpers.py") == "test"


def test_infer_kind_detects_test_name_suffix() -> None:
    assert cx.infer_kind("src/helpers_test.go") == "test"


def test_infer_kind_defaults_to_code() -> None:
    assert cx.infer_kind("packages/codd/lib/codd_common.py") == "code"


def test_extract_python_reads_module_docstring_annotation() -> None:
    text = (
        '"""\ncodd:implements design:codd-coherence-layer\n"""\n\ndef hello() -> None:\n    pass\n'
    )
    node, errors = cx.extract_code_node("packages/codd/scripts/example.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert errors == []
    assert node.node_id == "code:example"
    assert node.kind == "code"
    assert node.status == "active"
    assert node.depends_on == (
        cc.Dependency(
            id="design:codd-coherence-layer", relation="implements", confidence=INLINE_CONFIDENCE
        ),
    )


def test_extract_python_ignores_annotation_outside_docstring() -> None:
    text = (
        '"""通常の docstring。"""\n\nMESSAGE = "codd:implements design:should-not-be-picked-up"\n'
    )
    node, errors = cx.extract_code_node("packages/codd/scripts/example.py", text, INLINE_CONFIDENCE)
    assert node is None
    assert errors == []


def test_extract_python_returns_none_on_syntax_error() -> None:
    node, errors = cx.extract_code_node("broken.py", "def (:\n", INLINE_CONFIDENCE)
    assert node is None
    assert errors == []


def test_extract_python_supports_implicit_string_concatenation_docstring() -> None:
    text = '"codd:implements " "design:codd-coherence-layer"\n'
    node, errors = cx.extract_code_node("packages/codd/scripts/concat.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert errors == []
    assert node.depends_on[0].id == "design:codd-coherence-layer"


def test_extract_python_supports_parenthesized_docstring() -> None:
    text = '("""codd:implements design:codd-coherence-layer""")\n'
    node, errors = cx.extract_code_node("packages/codd/scripts/paren.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert errors == []
    assert node.depends_on[0].id == "design:codd-coherence-layer"


def test_extract_python_ignores_string_concatenation_expression() -> None:
    # `"""..."""  + "suffix"` は BinOp（二項演算式）であり、`ast.get_docstring()` は
    # Constant ではないため docstring と認識しない。先頭 STRING トークンだけを
    # 値化すると、この場合も docstring として誤抽出してしまう。
    text = '"""codd:implements design:should-not-be-picked-up""" + "suffix"\n'
    node, errors = cx.extract_code_node(
        "packages/codd/scripts/concat_expr.py", text, INLINE_CONFIDENCE
    )
    assert node is None
    assert errors == []


def test_extract_python_ignores_bytes_literal_as_first_statement() -> None:
    text = 'b"""codd:implements design:should-not-be-picked-up"""\n'
    node, errors = cx.extract_code_node(
        "packages/codd/scripts/bytes_first.py", text, INLINE_CONFIDENCE
    )
    assert node is None
    assert errors == []


def test_extract_python_ignores_fstring_as_first_statement() -> None:
    text = 'f"codd:implements design:should-not-be-picked-up {1}"\n'
    node, errors = cx.extract_code_node(
        "packages/codd/scripts/fstring_first.py", text, INLINE_CONFIDENCE
    )
    assert node is None
    assert errors == []


def test_extract_python_ignores_docstring_after_leading_statement() -> None:
    text = 'from __future__ import annotations\n"""codd:implements design:x"""\n'
    node, errors = cx.extract_code_node(
        "packages/codd/scripts/after_stmt.py", text, INLINE_CONFIDENCE
    )
    assert node is None
    assert errors == []


def test_extract_python_returns_none_without_annotation() -> None:
    text = '"""通常の docstring。codd と無関係。"""\n'
    node, errors = cx.extract_code_node("packages/codd/lib/plain.py", text, INLINE_CONFIDENCE)
    assert node is None
    assert errors == []


def test_extract_python_supports_explicit_node_id_and_kind() -> None:
    text = (
        '"""\n'
        "codd:node_id code:custom-slug\n"
        "codd:kind test\n"
        "codd:owner ai-orchestra\n"
        "codd:references adr:ADR-20260624-026\n"
        '"""\n'
    )
    node, errors = cx.extract_code_node("packages/codd/lib/anything.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert errors == []
    assert node.node_id == "code:custom-slug"
    assert node.kind == "test"
    assert node.owner == "ai-orchestra"
    assert node.depends_on == (
        cc.Dependency(
            id="adr:ADR-20260624-026", relation="references", confidence=INLINE_CONFIDENCE
        ),
    )


def test_extract_python_supports_multiple_dependencies() -> None:
    text = (
        '"""\n'
        "codd:implements design:codd-coherence-layer\n"
        "codd:references adr:ADR-20260624-026\n"
        '"""\n'
    )
    node, errors = cx.extract_code_node("packages/codd/scripts/codd.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert errors == []
    assert len(node.depends_on) == 2


def test_extract_python_reports_error_for_relation_without_value() -> None:
    text = '"""\ncodd:implements\n"""\n'
    node, errors = cx.extract_code_node(
        "packages/codd/lib/broken_annotation.py", text, INLINE_CONFIDENCE
    )
    assert node is not None
    assert node.depends_on == ()
    assert len(errors) == 1
    assert "codd:implements" in errors[0]
    assert "broken_annotation.py" in errors[0]


def test_extract_python_reserved_key_without_value_is_not_an_error() -> None:
    # 予約語（owner 等）は value 省略が許容される（依存宣言ではないため）。
    text = '"""\ncodd:owner\ncodd:implements design:codd-coherence-layer\n"""\n'
    node, errors = cx.extract_code_node(
        "packages/codd/lib/optional_owner.py", text, INLINE_CONFIDENCE
    )
    assert node is not None
    assert errors == []
    assert node.owner is None


def test_extract_line_comment_reads_leading_block() -> None:
    text = "// codd:implements design:codd-coherence-layer\n// 通常のコメント\n\nfunc main() {}\n"
    node, errors = cx.extract_code_node("src/main.go", text, INLINE_CONFIDENCE)
    assert node is not None
    assert errors == []
    assert node.node_id == "code:main"
    assert node.depends_on[0].relation == "implements"
    assert node.depends_on[0].confidence == INLINE_CONFIDENCE


def test_extract_line_comment_skips_shebang() -> None:
    text = "#!/usr/bin/env node\n// codd:implements design:codd-coherence-layer\n"
    node, errors = cx.extract_code_node("scripts/run.js", text, INLINE_CONFIDENCE)
    assert node is not None
    assert errors == []
    assert node.node_id == "code:run"


def test_extract_line_comment_stops_at_non_comment_line() -> None:
    text = "console.log('start')\n// codd:implements design:should-not-be-picked-up\n"
    node, errors = cx.extract_code_node("scripts/run.js", text, INLINE_CONFIDENCE)
    assert node is None
    assert errors == []


def test_extract_returns_none_for_unsupported_extension() -> None:
    node, errors = cx.extract_code_node(
        "docs/notes.txt", "codd:implements design:x", INLINE_CONFIDENCE
    )
    assert node is None
    assert errors == []


def test_extract_line_comment_supports_mjs_and_cjs_extensions() -> None:
    text = "// codd:implements design:codd-coherence-layer\n"
    node_mjs, errors_mjs = cx.extract_code_node("src/main.mjs", text, INLINE_CONFIDENCE)
    node_cjs, errors_cjs = cx.extract_code_node("src/main.cjs", text, INLINE_CONFIDENCE)
    assert node_mjs is not None
    assert node_cjs is not None
    assert errors_mjs == []
    assert errors_cjs == []
    assert node_mjs.node_id == "code:main"
    assert node_cjs.node_id == "code:main"


def test_extract_line_comment_supports_mts_and_cts_extensions() -> None:
    text = "// codd:implements design:codd-coherence-layer\n"
    node_mts, errors_mts = cx.extract_code_node("src/main.mts", text, INLINE_CONFIDENCE)
    node_cts, errors_cts = cx.extract_code_node("src/main.cts", text, INLINE_CONFIDENCE)
    assert node_mts is not None
    assert node_cts is not None
    assert errors_mts == []
    assert errors_cts == []
    assert node_mts.node_id == "code:main"
    assert node_cts.node_id == "code:main"


def test_is_supported_suffix_reflects_extract_code_node_coverage() -> None:
    assert cx.is_supported_suffix("src/main.py") is True
    assert cx.is_supported_suffix("src/main.ts") is True
    assert cx.is_supported_suffix("src/main.mts") is True
    assert cx.is_supported_suffix("src/main.cts") is True
    assert cx.is_supported_suffix("assets/logo.png") is False
    assert cx.is_supported_suffix("docs/notes.txt") is False


# ---------------------------------------------------------------------------
# BOM 除去（Issue #98 レビュー対応）
# ---------------------------------------------------------------------------


def test_extract_line_comment_strips_leading_bom() -> None:
    # BOM 付き JS/TS は先頭行が `﻿//` になり、BOM を除去しないと
    # 行コメント判定（startswith("//")）に失敗して注釈が無言でスキップされる。
    text = "﻿// codd:implements design:codd-coherence-layer\n"
    node, errors = cx.extract_code_node("src/main.ts", text, INLINE_CONFIDENCE)
    assert node is not None
    assert errors == []
    assert node.depends_on[0].id == "design:codd-coherence-layer"


def test_extract_python_strips_leading_bom() -> None:
    # BOM 付き Python は `ast.parse` が構文エラーになるため、docstring 抽出前に除去する。
    text = '﻿"""\ncodd:implements design:codd-coherence-layer\n"""\n'
    node, errors = cx.extract_code_node("src/main.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert errors == []
    assert node.depends_on[0].id == "design:codd-coherence-layer"


# ---------------------------------------------------------------------------
# ソース注釈の kind 語彙制限（Issue #98 レビュー対応）
# ---------------------------------------------------------------------------


def test_extract_rejects_non_code_test_kind_and_falls_back_to_inferred() -> None:
    text = '"""\ncodd:kind requirement\ncodd:implements design:x\n"""\n'
    node, errors = cx.extract_code_node("src/mod.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert node.kind == "code"
    assert len(errors) == 1
    assert "codd:kind requirement" in errors[0]


def test_extract_accepts_test_kind_for_source_annotation() -> None:
    text = '"""\ncodd:kind test\ncodd:implements design:x\n"""\n'
    node, errors = cx.extract_code_node("src/mod.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert node.kind == "test"
    assert errors == []


# ---------------------------------------------------------------------------
# 不正な注釈構文の検出（Issue #98 レビュー対応）
# ---------------------------------------------------------------------------


def test_extract_reports_malformed_annotation_hyphenated_key() -> None:
    text = '"""\ncodd:node-id code:custom\ncodd:implements design:x\n"""\n'
    node, errors = cx.extract_code_node("src/mod.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert any("codd:node-id" in e for e in errors)


def test_extract_reports_malformed_annotation_equals_syntax() -> None:
    text = '"""\ncodd:node_id=code:custom\ncodd:implements design:x\n"""\n'
    node, errors = cx.extract_code_node("src/mod.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert any("codd:node_id=code:custom" in e for e in errors)
    assert node.node_id == "code:mod"


def test_extract_ignores_ordinary_comment_not_prefixed_with_codd() -> None:
    text = "// この関数は codd の実装例です\n// codd:implements design:x\n"
    node, errors = cx.extract_code_node("src/main.go", text, INLINE_CONFIDENCE)
    assert node is not None
    assert errors == []


def test_extract_python_docstring_survives_later_token_error() -> None:
    # 先頭の文（docstring）の終端が判明した時点で tokenize を打ち切るため、
    # 後方の未閉じ文字列リテラル由来の TokenError に巻き込まれず、有効な
    # 先頭注釈を取り出せる。
    text = (
        '"""\ncodd:implements design:codd-coherence-layer\n"""\n\n'
        'def broken():\n    s = "unterminated\n'
    )
    node, errors = cx.extract_code_node("src/mod.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert errors == []
    assert node.depends_on[0].id == "design:codd-coherence-layer"


def test_extract_python_module_leading_indent_is_not_docstring() -> None:
    text = '    """\ncodd:implements design:x\n"""\n'
    node, errors = cx.extract_code_node("src/mod.py", text, INLINE_CONFIDENCE)
    assert node is None
    assert errors == []


def test_extract_reports_malformed_annotation_duplicate_node_id() -> None:
    text = (
        '"""\ncodd:node_id code:first\ncodd:node_id code:second\n'
        "codd:kind code\ncodd:kind requirement\n"
        'codd:implements design:x\n"""\n'
    )
    node, errors = cx.extract_code_node("src/mod.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert node.node_id == "code:first"
    assert node.kind == "code"
    assert any("codd:node_id" in e and "2 回" in e for e in errors)
    assert any("codd:kind" in e and "2 回" in e for e in errors)


def test_extract_reports_malformed_annotation_duplicate_status_and_owner() -> None:
    text = (
        '"""\ncodd:status active\ncodd:status draft\n'
        "codd:owner team-a\ncodd:owner team-b\n"
        'codd:implements design:x\n"""\n'
    )
    node, errors = cx.extract_code_node("src/mod.py", text, INLINE_CONFIDENCE)
    assert node is not None
    assert node.status == "active"
    assert node.owner == "team-a"
    assert any("codd:status" in e and "2 回" in e for e in errors)
    assert any("codd:owner" in e and "2 回" in e for e in errors)
