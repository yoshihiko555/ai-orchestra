"""Anthropic Messages API の一回の呼び出し。"""

from __future__ import annotations

import base64
from collections.abc import Callable
from typing import Any

from .errors import classify_anthropic
from .sdk_logging import redact_sdk_logs
from .types import LLMError, LLMRequest, LLMResponse

_DEFAULT_OUTPUT_EFFORT = "medium"
# pause_turn（サーバー側の検索ループの反復上限）から再開する回数の上限。
# 測っていない新しい値。web search 1 回あたりの pause_turn の回数を測って決める。
_MAX_PAUSE_RESUMES = 3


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
            messages: list[dict] = [{"role": "user", "content": content}]
            texts: list[str] = []
            for _ in range(_MAX_PAUSE_RESUMES + 1):
                # thinking・長い出力・web search で一回の要求が timeout_sec（既定 120 秒）を
                # 超えても、受信が続いていれば切れないよう、ストリームで受けて最後のメッセージだけを使う。
                with client.messages.stream(
                    model=request.model,
                    messages=messages,
                    max_tokens=request.max_output_tokens,
                    output_config={"effort": request.effort or _DEFAULT_OUTPUT_EFFORT},
                    **options,
                ) as stream:
                    response = stream.get_final_message()
                texts.extend(block.text for block in response.content if block.type == "text")
                if response.stop_reason != "pause_turn":
                    break
                # 検索のループが反復上限で止まった。応答をそのまま assistant として
                # 足して再送すると、サーバーが続きから再開する（user の発話は足さない）。
                messages = [*messages, {"role": "assistant", "content": response.content}]
            else:
                raise LLMError(
                    "api_error",
                    "API error: 検索が再開の上限回数を超えて続き、回答が完成しませんでした。",
                )
            if response.stop_reason == "refusal":
                raise LLMError(
                    "api_error", "API error: モデルが安全上の理由で回答を返しませんでした。"
                )
            text = "".join(texts)
            if not text.strip():
                if response.stop_reason == "max_tokens":
                    # thinking も max_tokens に数えられるため、本文の前に上限へ達することがある。
                    raise LLMError(
                        "api_error",
                        "API error: 出力上限に達し、本文が返りませんでした。"
                        "max_output_tokens を増やしてください。",
                    )
                raise LLMError("api_error", "API error: モデルが本文を返しませんでした。")
            return LLMResponse(text)
    except LLMError:
        raise
    except Exception as exc:
        raise classify_anthropic(exc) from None
