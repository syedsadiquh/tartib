"""OpenAI-compatible chat client for natural-language capture (IN-12, CAP-7, D-19).

One request shape, one failure type. Anything that goes wrong — a refused connection, a
timeout, a non-200, a body that is not the JSON object we asked for — is
:class:`LlmUnavailable`, so the caller can fall back to the deterministic parser without
enumerating provider errors. The content is never logged: only the model and the token
counts, which is enough to see cost without storing what the owner typed.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)

#: CAP-7: deterministic extraction, so the sampler is pinned to greedy decoding.
TEMPERATURE = 0

#: The response format the provider must honour: one JSON object, no prose.
JSON_OBJECT = "json_object"


class LlmUnavailable(RuntimeError):
    """The model could not be asked, or answered with something unusable."""


@dataclass(frozen=True, slots=True)
class ChatReply:
    """The JSON object the model returned, plus the usage we are allowed to log."""

    payload: dict[str, Any]
    prompt_tokens: int
    completion_tokens: int


class LlmClient:
    """``POST {base_url}/chat/completions`` with JSON mode and greedy decoding."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        timeout_sec: float,
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_sec = timeout_sec
        self._client = client

    def chat_json(self, *, system: str, user: str) -> ChatReply:
        """Ask for one JSON object; raise :class:`LlmUnavailable` on any deviation."""
        body = {
            "model": self.model,
            "temperature": TEMPERATURE,
            "response_format": {"type": JSON_OBJECT},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        response = self._post(body)
        if response.status_code != httpx.codes.OK:
            raise LlmUnavailable(f"LLM answered HTTP {response.status_code}")
        try:
            document = response.json()
        except ValueError as error:
            raise LlmUnavailable("LLM answered with a body that is not JSON") from error
        if not isinstance(document, dict):
            raise LlmUnavailable("LLM answered with a JSON value that is not an object")
        choices = document.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LlmUnavailable("LLM answered with no choices")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise LlmUnavailable("LLM answered with an empty message")
        try:
            payload = json.loads(content)
        except ValueError as error:
            raise LlmUnavailable("LLM message was not the JSON object it promised") from error
        if not isinstance(payload, dict):
            raise LlmUnavailable("LLM message was not the JSON object it promised")
        usage = document.get("usage")
        prompt_tokens = _int_field(usage, "prompt_tokens")
        completion_tokens = _int_field(usage, "completion_tokens")
        logger.info(
            "llm chat: model=%s prompt_tokens=%d completion_tokens=%d",
            self.model,
            prompt_tokens,
            completion_tokens,
        )
        return ChatReply(
            payload=payload, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
        )

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        client = self._client
        try:
            if client is None:
                with httpx.Client(timeout=self.timeout_sec) as owned:
                    return owned.post(url, json=body, headers=headers)
            return client.post(url, json=body, headers=headers)
        except httpx.HTTPError as error:
            raise LlmUnavailable(f"LLM request failed: {type(error).__name__}") from error


def _int_field(payload: Any, name: str) -> int:
    if not isinstance(payload, dict):
        return 0
    value = payload.get(name)
    return value if isinstance(value, int) else 0
