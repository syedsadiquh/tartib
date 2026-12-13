"""IN-15: the Google client's ``events.watch`` / ``channels.stop`` adapter."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from scheduler.integrations.google.client import GoogleCalendarClient
from scheduler.integrations.google.port import GoogleApiError

EXPIRES_MS = 1797139200000  # 2026-12-13T00:00:00Z, as Google reports it


class _Request:
    def __init__(self, payload: dict[str, Any] | None = None, error: Exception | None = None):
        self._payload = payload or {}
        self._error = error

    def execute(self) -> dict[str, Any]:
        if self._error is not None:
            raise self._error
        return self._payload


class _Service:
    """The two sub-resources the watch adapter touches."""

    def __init__(self, watch=None, stop=None):
        self._watch = watch or _Request({})
        self._stop = stop or _Request({})
        self.watch_kwargs: dict[str, Any] = {}
        self.stop_kwargs: dict[str, Any] = {}

    def events(self):
        service = self

        class _Events:
            def watch(self, **kwargs):
                service.watch_kwargs = kwargs
                return service._watch

        return _Events()

    def channels(self):
        service = self

        class _Channels:
            def stop(self, **kwargs):
                service.stop_kwargs = kwargs
                return service._stop

        return _Channels()


def _client(service: _Service) -> GoogleCalendarClient:
    return GoogleCalendarClient(None, ZoneInfo("UTC"), service=service)


def test_watch_sends_the_documented_body_and_reads_expiry() -> None:
    service = _Service(_Request({"resourceId": "res-7", "expiration": str(EXPIRES_MS)}))

    handle = _client(service).watch_events(
        "primary", channel_id="chan-1", address="https://api.test/hook", token="tok", ttl_seconds=7
    )

    body = service.watch_kwargs["body"]
    assert service.watch_kwargs["calendarId"] == "primary"
    assert body["type"] == "web_hook"
    assert body["address"] == "https://api.test/hook"
    assert body["token"] == "tok"
    assert body["params"] == {"ttl": "7"}
    assert handle.channel_id == "chan-1"
    assert handle.resource_id == "res-7"
    assert handle.expires_at == datetime.fromtimestamp(EXPIRES_MS / 1000, UTC)


def test_a_watch_without_a_resource_id_is_a_provider_error() -> None:
    service = _Service(_Request({}))

    with pytest.raises(GoogleApiError) as caught:
        _client(service).watch_events(
            "primary", channel_id="c", address="a", token="t", ttl_seconds=1
        )

    assert caught.value.status == 502


def test_stop_sends_the_channel_and_ignores_an_expired_one() -> None:
    service = _Service(stop=_Request({}))

    _client(service).stop_channel("chan-1", "res-7")

    assert service.stop_kwargs["body"] == {"id": "chan-1", "resourceId": "res-7"}

    expired = _Service(stop=_Request(error=GoogleApiError(404, "Channel not found")))
    # Google forgets channels once they expire; stopping one twice must not fail a renewal.
    _client(expired).stop_channel("chan-1", "res-7")

    refused = _Service(stop=_Request(error=GoogleApiError(403, "Forbidden")))
    with pytest.raises(GoogleApiError):
        _client(refused).stop_channel("chan-1", "res-7")
