"""Anthropic Messages API の一回の呼び出し。"""

from __future__ import annotations

import base64
from collections.abc import Callable
from typing import Any

from .errors import classify_anthropic
from .sdk_logging import redact_sdk_logs
from .types import LLMError, LLMRequest, LLMResponse

_OUTPUT_EFFORT = "medium"


def _client_factory() -> Callable[..., Any]:
    from anthropic import Anthropic

    return Anthropic


def call(
    request: LLMRequest, api_key: str, client_factory: Callable[..., Any] | None = None
) -> LLMResponse:
    content: list[dict] = [{"type": "text", "text": request.prompt}]
    for attachment in request.attachments:
        content.append(
            {
                "type": "document" if attachment.mime_type == "application/pdf" else "image",
                "source": {
                    "type": "base64",
                    "media_type": attachment.mime_type,
                    "data": base64.b64encode(attachment.data).decode("ascii"),
                },
            }
        )
    options = (
        {"tools": [{"type": "web_search_20250305", "name": "web_search"}]}
        if request.web_search
        else {}
    )
    try:
        factory = client_factory if client_factory is not None else _client_factory()
        with (
            redact_sdk_logs(),
            factory(api_key=api_key, timeout=request.timeout_sec, max_retries=0) as client,
        ):
            response = client.messages.create(
                model=request.model,
                messages=[{"role": "user", "content": content}],
                max_tokens=request.max_output_tokens,
                output_config={"effort": _OUTPUT_EFFORT},
                **options,
            )
            if response.stop_reason == "refusal":
                raise LLMError(
                    "api_error", "API error: モデルが安全上の理由で回答を返しませんでした。"
                )
            text = "".join(block.text for block in response.content if block.type == "text")
            if response.stop_reason == "max_tokens" and not text:
                # thinking も max_tokens に数えられるため、本文が始まる前に上限へ達することがある。
                raise LLMError(
                    "api_error",
                    "API error: 出力上限に達し、本文が返りませんでした。"
                    "max_output_tokens を増やしてください。",
                )
            return LLMResponse(text)
    except LLMError:
        raise
    except Exception as exc:
        raise classify_anthropic(exc) from None
