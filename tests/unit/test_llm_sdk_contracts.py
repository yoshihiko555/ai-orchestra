"""llm extra 導入時に実 SDK の HTTP 直列化と例外変換をオフラインで確かめる。"""

from __future__ import annotations

import json
import logging

import pytest
from lib.llm import anthropic_provider, gemini_provider, openai_provider
from lib.llm.types import Attachment, LLMError, LLMRequest

from tests.unit.llm_sdk_support import anthropic_answer_sse


@pytest.mark.parametrize(
    ("provider", "status", "error", "category"),
    [
        *[
            (
                "anthropic",
                429,
                {"type": "rate_limit_error", "details": {"error_code": code}},
                "quota_exhausted",
            )
            for code in (
                "enforced_spend_limit_reached",
                "contract_spend_limit_reached",
                "linked_organization_spend_limit_reached",
            )
        ],
        ("anthropic", 400, {"type": "billing_error"}, "quota_exhausted"),
        ("gemini", 401, {"code": 401, "status": "UNAUTHENTICATED"}, "auth_error"),
        ("gemini", 403, {"code": 403, "status": "PERMISSION_DENIED"}, "auth_error"),
        ("gemini", 429, {"code": 429, "status": "RESOURCE_EXHAUSTED"}, "rate_limited"),
        ("openai", 403, {"code": "permission_denied"}, "auth_error"),
    ],
)
def test_sdk_structured_error_codes_reach_shared_classifiers(
    sdk_environment, sdk_client_factory, provider, status, error, category, caplog
):
    from tests.unit.llm_sdk_support import assert_no_error_details

    caplog.set_level(logging.DEBUG)
    requests = []

    def handle(request):
        requests.append(request)
        return sdk_environment.http.Response(
            status,
            json={"error": {**error, "message": "body-private-responsemarker"}},
            headers={"x-private": "header-private-headermarker"},
        )

    adapter = {
        "anthropic": anthropic_provider,
        "openai": openai_provider,
        "gemini": gemini_provider,
    }[provider]
    request = LLMRequest("test-model", "質問", (), False, 3, 123)
    with pytest.raises(LLMError) as caught:
        adapter.call(
            request,
            "dummy-private-credentialmarker",
            client_factory=sdk_client_factory(provider, handle),
        )

    assert caught.value.category == category
    assert len(requests) == 1
    assert_no_error_details(str(caught.value), caplog.text)


@pytest.mark.parametrize("provider", ["anthropic", "openai", "gemini"])
@pytest.mark.parametrize("mode", ["answer", "timeout", "api_error"])
def test_real_sdk_request_and_error_contracts_without_network(
    sdk_environment, sdk_client_factory, provider, mode, caplog
):
    sdk = sdk_environment
    caplog.set_level(logging.DEBUG)
    requests = []
    responses = {
        "openai": {
            "id": "resp_test",
            "object": "response",
            "created_at": 0,
            "status": "completed",
            "model": "test-model",
            "output": [
                {
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [
                        {"type": "output_text", "text": "offline answer", "annotations": []}
                    ],
                }
            ],
        },
        "gemini": {
            "candidates": [
                {
                    "content": {"role": "model", "parts": [{"text": "offline answer"}]},
                    "finishReason": "STOP",
                }
            ],
        },
    }

    def handle(http_request):
        requests.append(http_request)
        if mode == "timeout":
            raise sdk.http.ReadTimeout("dummy-private-credentialmarker", request=http_request)
        if mode == "api_error":
            return sdk.http.Response(
                500,
                json={
                    "error": {
                        "code": 500,
                        "type": "api_error",
                        "message": "dummy-private-credentialmarker",
                    }
                },
            )
        if provider == "anthropic":
            return sdk.http.Response(
                200,
                content=anthropic_answer_sse("offline answer"),
                headers={"content-type": "text/event-stream"},
            )
        return sdk.http.Response(200, json=responses[provider])

    factory = sdk_client_factory(provider, handle)
    request = LLMRequest(
        "test-model",
        "質問",
        (
            Attachment("image.png", "image/png", b"dummy-image"),
            Attachment("document.pdf", "application/pdf", b"dummy-pdf"),
        ),
        True,
        3,
        123,
    )
    adapter = {
        "anthropic": anthropic_provider,
        "openai": openai_provider,
        "gemini": gemini_provider,
    }[provider]
    if mode == "answer":
        assert (
            adapter.call(request, "dummy-private-credentialmarker", client_factory=factory).text
            == "offline answer"
        )
    else:
        with pytest.raises(LLMError) as caught:
            adapter.call(request, "dummy-private-credentialmarker", client_factory=factory)
        assert caught.value.category == ("timeout" if mode == "timeout" else "api_error")
        assert "dummy-private" not in str(caught.value)
        assert "credentialmarker" not in str(caught.value)

    assert len(requests) == 1
    assert "dummy-private" not in caplog.text
    assert "credentialmarker" not in caplog.text
    body = json.loads(requests[0].content)
    assert "dummy-private" not in requests[0].content.decode()
    if provider == "gemini":
        assert body["tools"] == [{"googleSearch": {}}]
        assert body["generationConfig"]["maxOutputTokens"] == 123
    else:
        assert body["model"] == "test-model"
        assert body["tools"][0]["type"].startswith("web_search")
    if provider == "anthropic":
        assert body["stream"] is True


def _stream_response(sdk, chunks):
    return sdk.http.Response(200, content=chunks, headers={"content-type": "text/event-stream"})


def _anthropic_failures(monkeypatch):
    seen = []
    original = anthropic_provider.classify_anthropic

    def record(exc):
        seen.append(exc)
        return original(exc)

    monkeypatch.setattr(anthropic_provider, "classify_anthropic", record)
    return seen


def test_anthropic_stream_stall_after_start_is_classified_as_timeout(
    sdk_environment, sdk_client_factory, monkeypatch, caplog
):
    from tests.unit.llm_sdk_support import anthropic_partial_sse, assert_no_error_details

    sdk = sdk_environment
    caplog.set_level(logging.DEBUG)
    seen = _anthropic_failures(monkeypatch)

    def body():
        yield anthropic_partial_sse().encode()
        raise sdk.http.ReadTimeout("dummy-private-credentialmarker")

    def handle(http_request):
        return _stream_response(sdk, body())

    request = LLMRequest("test-model", "質問", (), False, 3, 123)
    with pytest.raises(LLMError) as caught:
        anthropic_provider.call(
            request,
            "dummy-private-credentialmarker",
            client_factory=sdk_client_factory("anthropic", handle),
        )

    assert caught.value.category == "timeout"
    # SDK の版で、包まれた APITimeoutError か httpx の ReadTimeout のどちらかが届く。
    assert [type(exc).__name__ for exc in seen] in (["APITimeoutError"], ["ReadTimeout"])
    assert_no_error_details(str(caught.value), caplog.text)


def test_anthropic_sse_error_event_after_200_is_classified_as_api_error(
    sdk_environment, sdk_client_factory, monkeypatch, caplog
):
    from tests.unit.llm_sdk_support import anthropic_partial_sse, assert_no_error_details

    sdk = sdk_environment
    caplog.set_level(logging.DEBUG)
    seen = _anthropic_failures(monkeypatch)
    error = {
        "type": "error",
        "error": {"type": "overloaded_error", "message": "dummy-private-credentialmarker"},
    }
    chunks = [
        anthropic_partial_sse().encode(),
        f"event: error\ndata: {json.dumps(error)}\n\n".encode(),
    ]

    def handle(http_request):
        return _stream_response(sdk, iter(chunks))

    request = LLMRequest("test-model", "質問", (), False, 3, 123)
    with pytest.raises(LLMError) as caught:
        anthropic_provider.call(
            request,
            "dummy-private-credentialmarker",
            client_factory=sdk_client_factory("anthropic", handle),
        )

    assert caught.value.category == "api_error"
    assert len(seen) == 1
    assert type(seen[0]).__name__ == "APIStatusError"
    assert seen[0].status_code == 200
    assert_no_error_details(str(caught.value), caplog.text)
