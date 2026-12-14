"""SDK 境界の失敗を、実 API に接続せず共通エラーへ変換する。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from lib.llm import anthropic_provider, gemini_provider, openai_provider
from lib.llm.types import Attachment, LLMError, LLMRequest


class APITimeoutError(Exception):
    """Anthropic / OpenAI の公開例外名を再現する SDK ダブル。"""


class TimeoutException(Exception):
    """Google SDK の HTTP transport が使う例外階層のダブル。"""


class ReadTimeout(TimeoutException):
    """具体的な transport timeout。"""


class APIError(Exception):
    """API 失敗のダブル。詳細な例外文を外へ出さないことを観測する。"""


@pytest.fixture
def llm_request() -> LLMRequest:
    return LLMRequest("test-model", "質問", (), False, 17, 123)


def _anthropic_client(*responses: SimpleNamespace) -> MagicMock:
    client = MagicMock()
    client.__enter__.return_value = client
    stream = client.messages.stream.return_value.__enter__.return_value
    stream.get_final_message.side_effect = responses
    return client


@pytest.fixture
def paused_response() -> SimpleNamespace:
    return SimpleNamespace(
        content=[
            SimpleNamespace(type="text", text="前半"),
            SimpleNamespace(type="server_tool_use"),
        ],
        stop_reason="pause_turn",
    )


@pytest.mark.parametrize(
    ("provider", "resource", "method", "error", "category"),
    [
        (anthropic_provider, "messages", "stream", APITimeoutError, "timeout"),
        (openai_provider, "responses", "create", APITimeoutError, "timeout"),
        (gemini_provider, "models", "generate_content", ReadTimeout, "timeout"),
        (anthropic_provider, "messages", "stream", APIError, "api_error"),
        (openai_provider, "responses", "create", APIError, "api_error"),
        (gemini_provider, "models", "generate_content", APIError, "api_error"),
    ],
)
def test_sdk_failures_are_classified_without_secret_and_client_is_released(
    llm_request, provider, resource, method, error, category, capsys, caplog
) -> None:
    operation = Mock(side_effect=error("dummy-private-credentialmarker"))
    client = MagicMock(spec=[resource, "__enter__", "__exit__"])
    setattr(client, resource, SimpleNamespace(**{method: operation}))
    client.__enter__.return_value = client
    factory = Mock(return_value=client)

    with pytest.raises(LLMError) as caught:
        provider.call(llm_request, "dummy-private-credentialmarker", client_factory=factory)

    assert caught.value.category == category
    operation.assert_called_once()
    client.__exit__.assert_called_once()
    captured = capsys.readouterr()
    for output in (str(caught.value), captured.out, captured.err, caplog.text):
        assert "dummy-private" not in output
        assert "credentialmarker" not in output


def test_anthropic_uses_stream_and_extracts_text_among_server_tool_blocks(
    llm_request: LLMRequest,
) -> None:
    final = SimpleNamespace(
        content=[
            SimpleNamespace(type="server_tool_use"),
            SimpleNamespace(type="text", text="根拠"),
            SimpleNamespace(type="web_search_tool_result"),
            SimpleNamespace(type="text", text="と結論"),
        ],
        stop_reason="end_turn",
    )
    client = _anthropic_client(final)
    factory = Mock(return_value=client)

    response = anthropic_provider.call(llm_request, "dummy-key", client_factory=factory)

    assert response.text == "根拠と結論"
    factory.assert_called_once_with(api_key="dummy-key", timeout=17, max_retries=0)
    client.messages.stream.assert_called_once_with(
        model="test-model",
        messages=[{"role": "user", "content": [{"type": "text", "text": "質問"}]}],
        max_tokens=123,
        output_config={"effort": "medium"},
    )
    client.messages.create.assert_not_called()
    stream_context = client.messages.stream.return_value
    stream_context.__enter__.return_value.get_final_message.assert_called_once_with()
    stream_context.__exit__.assert_called_once()
    client.__exit__.assert_called_once()


@pytest.mark.parametrize(
    ("stop_reason", "expected"),
    [
        ("end_turn", "API error: モデルが本文を返しませんでした。"),
        ("stop_sequence", "API error: モデルが本文を返しませんでした。"),
        ("refusal", "API error: モデルが安全上の理由で回答を返しませんでした。"),
        (
            "max_tokens",
            "API error: 出力上限に達し、本文が返りませんでした。"
            "max_output_tokens を増やしてください。",
        ),
    ],
)
def test_anthropic_reports_fixed_error_when_response_has_no_text(
    llm_request: LLMRequest, stop_reason: str, expected: str
) -> None:
    content = [SimpleNamespace(type="thinking", thinking="非公開の応答本文")]
    client = _anthropic_client(SimpleNamespace(content=content, stop_reason=stop_reason))

    with pytest.raises(LLMError) as caught:
        anthropic_provider.call(llm_request, "dummy-key", client_factory=Mock(return_value=client))

    assert caught.value.category == "api_error"
    assert str(caught.value) == expected


@pytest.mark.parametrize("text", [" \n", "\t"])
@pytest.mark.parametrize(
    ("stop_reason", "expected"),
    [
        (
            "max_tokens",
            "API error: 出力上限に達し、本文が返りませんでした。"
            "max_output_tokens を増やしてください。",
        ),
        ("end_turn", "API error: モデルが本文を返しませんでした。"),
    ],
)
def test_anthropic_reports_fixed_error_when_text_is_only_whitespace(
    llm_request: LLMRequest, text: str, stop_reason: str, expected: str
) -> None:
    final = SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)], stop_reason=stop_reason
    )
    client = _anthropic_client(final)

    with pytest.raises(LLMError) as caught:
        anthropic_provider.call(llm_request, "dummy-key", client_factory=Mock(return_value=client))

    assert caught.value.category == "api_error"
    assert str(caught.value) == expected


@pytest.mark.parametrize("text", ["回答の一部", "  回答  "])
def test_anthropic_returns_nonempty_text_at_output_limit(
    llm_request: LLMRequest, text: str
) -> None:
    final = SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)], stop_reason="max_tokens"
    )
    client = _anthropic_client(final)

    response = anthropic_provider.call(
        llm_request, "dummy-key", client_factory=Mock(return_value=client)
    )

    assert response.text == text


def test_anthropic_resumes_a_paused_turn_and_joins_text(
    llm_request: LLMRequest, paused_response: SimpleNamespace
) -> None:
    final = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="後半")], stop_reason="end_turn"
    )
    client = _anthropic_client(paused_response, final)

    response = anthropic_provider.call(
        llm_request, "dummy-key", client_factory=Mock(return_value=client)
    )

    assert response.text == "前半後半"
    assert client.messages.stream.call_count == 2
    first, second = client.messages.stream.call_args_list
    user_message = {"role": "user", "content": [{"type": "text", "text": "質問"}]}
    assert first.kwargs["messages"] == [user_message]
    assert second.kwargs == {
        **first.kwargs,
        "messages": [user_message, {"role": "assistant", "content": paused_response.content}],
    }


def test_anthropic_reports_error_when_pause_resume_limit_is_exhausted(
    llm_request: LLMRequest, paused_response: SimpleNamespace
) -> None:
    client = _anthropic_client(*([paused_response] * 4))

    with pytest.raises(LLMError) as caught:
        anthropic_provider.call(llm_request, "dummy-key", client_factory=Mock(return_value=client))

    assert client.messages.stream.call_count == 4
    assert caught.value.category == "api_error"
    assert str(caught.value) == (
        "API error: 検索が再開の上限回数を超えて続き、回答が完成しませんでした。"
    )


def test_anthropic_reports_final_refusal_after_resuming(
    llm_request: LLMRequest, paused_response: SimpleNamespace
) -> None:
    final = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="拒否された応答の本文")], stop_reason="refusal"
    )
    client = _anthropic_client(paused_response, final)

    with pytest.raises(LLMError) as caught:
        anthropic_provider.call(llm_request, "dummy-key", client_factory=Mock(return_value=client))

    assert caught.value.category == "api_error"
    assert str(caught.value) == "API error: モデルが安全上の理由で回答を返しませんでした。"


def test_anthropic_keeps_earlier_text_when_final_truncated_turn_has_no_text(
    llm_request: LLMRequest, paused_response: SimpleNamespace
) -> None:
    final = SimpleNamespace(content=[], stop_reason="max_tokens")
    client = _anthropic_client(paused_response, final)

    response = anthropic_provider.call(
        llm_request, "dummy-key", client_factory=Mock(return_value=client)
    )

    assert client.messages.stream.call_count == 2
    assert response.text == "前半"


def test_gemini_gif_is_rejected_before_client_creation(llm_request) -> None:
    from dataclasses import replace

    request = replace(llm_request, attachments=(Attachment("image.gif", "image/gif", b"GIF89a"),))
    factory = Mock()

    with pytest.raises(LLMError) as caught:
        gemini_provider.call(request, "dummy-key", client_factory=factory)

    assert caught.value.category == "unsupported_attachment"
    factory.assert_not_called()
