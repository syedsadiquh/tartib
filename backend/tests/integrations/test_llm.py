"""IN-12: the LLM client's request shape, its failure modes and its logging."""

from __future__ import annotations

import json

import httpx
import pytest

import scheduler.integrations.llm as llm_module
from scheduler.integrations.llm import LlmClient, LlmUnavailable


def _client(handler, timeout: float = 1.0) -> LlmClient:
    return LlmClient(
        api_key="key-1",
        base_url="https://llm.test/v1",
        model="deepseek-chat",
        timeout_sec=timeout,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def _ok(payload: dict, *, prompt_tokens: int = 11, completion_tokens: int = 7):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(payload)}}],
                "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
            },
        )

    return handler


def test_the_request_is_greedy_json_mode_with_both_messages() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers.get("Authorization")
        return _ok({"rows": [{"title": "Write migration"}]})(request)

    reply = _client(handler).chat_json(system="system text", user="read a chapter, 2h")

    assert seen["url"] == "https://llm.test/v1/chat/completions"
    assert seen["auth"] == "Bearer key-1"
    assert seen["body"]["model"] == "deepseek-chat"
    assert seen["body"]["temperature"] == 0
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert [message["role"] for message in seen["body"]["messages"]] == ["system", "user"]
    assert reply.payload == {"rows": [{"title": "Write migration"}]}
    assert (reply.prompt_tokens, reply.completion_tokens) == (11, 7)


def test_a_non_200_is_unavailable() -> None:
    handler = lambda request: httpx.Response(429, json={"error": "slow down"})  # noqa: E731

    with pytest.raises(LlmUnavailable) as caught:
        _client(handler).chat_json(system="s", user="u")

    assert "HTTP 429" in str(caught.value)


def test_a_message_that_is_not_json_is_unavailable() -> None:
    handler = lambda request: httpx.Response(  # noqa: E731
        200, json={"choices": [{"message": {"content": "Sure! Here are your tasks:"}}]}
    )

    with pytest.raises(LlmUnavailable):
        _client(handler).chat_json(system="s", user="u")


def test_a_reply_without_choices_is_unavailable() -> None:
    handler = lambda request: httpx.Response(200, json={"choices": []})  # noqa: E731

    with pytest.raises(LlmUnavailable):
        _client(handler).chat_json(system="s", user="u")


def test_a_transport_error_is_unavailable_not_an_httpx_type() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    with pytest.raises(LlmUnavailable):
        _client(handler).chat_json(system="s", user="u")


def test_only_usage_is_logged_never_the_content(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, tuple]] = []
    monkeypatch.setattr(
        llm_module.logger, "info", lambda message, *args: calls.append((message, args))
    )

    _client(_ok({"rows": [{"title": "Secret project name"}]})).chat_json(system="s", user="u")

    (message, args) = calls[-1]
    rendered = message % args
    assert "prompt_tokens=11" in rendered
    assert "completion_tokens=7" in rendered
    # Nothing that came back from the model is ever handed to the log.
    assert all("Secret project name" not in text for text in (message, str(args)))
