"""Google Calendar REST adapter behind the shared port."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from googleapiclient.discovery import build  # type: ignore[import-untyped]
from googleapiclient.errors import HttpError  # type: ignore[import-untyped]

from scheduler.clock import now
from scheduler.integrations.google.port import (
    CalendarEvent,
    CalendarInfo,
    EventBody,
    EventPage,
    EventRef,
    GoogleApiError,
    WatchHandle,
    event_datetime,
)

MAX_RATE_LIMIT_ATTEMPTS = 3
MAX_RATE_LIMIT_BACKOFF_SEC = 8.0
INITIAL_RATE_LIMIT_BACKOFF_SEC = 1.0
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}

#: Google answers ``channels.stop`` with 404 once the channel has already expired.
CHANNEL_ALREADY_GONE = 404

#: Google reports a channel's expiry as epoch milliseconds.
EPOCH_MILLISECONDS = 1000


def _channel_expiry(response: dict[str, Any], ttl_seconds: int) -> datetime:
    """Read ``expiration`` (epoch ms) and fall back to the requested TTL."""
    raw = response.get("expiration")
    if raw is None:
        return now() + timedelta(seconds=ttl_seconds)
    return datetime.fromtimestamp(int(raw) / EPOCH_MILLISECONDS, UTC)


class GoogleCalendarClient:
    """Google API client that normalizes provider data and limits 429 retries."""

    def __init__(
        self,
        credentials: Any,
        tz: ZoneInfo,
        *,
        service: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.credentials = credentials
        self.tz = tz
        self._service = service
        self._sleep = sleep

    def _api(self) -> Any:
        if self._service is None:
            self._service = build(
                "calendar",
                "v3",
                credentials=self.credentials,
                cache_discovery=False,
            )
        return self._service

    @staticmethod
    def _error(exc: HttpError) -> GoogleApiError:
        status = int(exc.resp.status)
        reason = f"Google Calendar API returned HTTP {status}"
        try:
            payload = json.loads(exc.content.decode("utf-8"))
            message = payload.get("error", {}).get("message")
            if isinstance(message, str) and message:
                reason = message
        except AttributeError, UnicodeDecodeError, json.JSONDecodeError, TypeError:
            pass
        return GoogleApiError(status, reason)

    def _execute(self, request: Any) -> Any:
        delay = INITIAL_RATE_LIMIT_BACKOFF_SEC
        for attempt in range(MAX_RATE_LIMIT_ATTEMPTS):
            try:
                return request.execute()
            except HttpError as exc:
                error = self._error(exc)
                if (
                    error.status != 429
                    or attempt + 1 >= MAX_RATE_LIMIT_ATTEMPTS
                    or delay > MAX_RATE_LIMIT_BACKOFF_SEC
                ):
                    raise error from exc
                self._sleep(delay)
                delay *= 2
        raise GoogleApiError(503, "Google Calendar request did not complete")

    def list_calendars(self) -> list[CalendarInfo]:
        calendars: list[CalendarInfo] = []
        page_token: str | None = None
        while True:
            params: dict[str, object] = {"maxResults": 250}
            if page_token is not None:
                params["pageToken"] = page_token
            result = self._execute(self._api().calendarList().list(**params))
            for item in result.get("items", []):
                if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                    continue
                calendars.append(
                    CalendarInfo(
                        id=item["id"],
                        summary=str(item.get("summary", "")),
                        color=item.get("backgroundColor"),
                        access_role=str(item.get("accessRole", "reader")),
                        primary=bool(item.get("primary", False)),
                    )
                )
            page_token = result.get("nextPageToken")
            if not isinstance(page_token, str) or not page_token:
                return calendars

    def list_events(
        self,
        cal_id: str,
        *,
        sync_token: str | None,
        time_min: datetime | None,
        time_max: datetime | None,
    ) -> EventPage:
        events: list[CalendarEvent] = []
        page_token: str | None = None
        next_sync_token: str | None = None
        while True:
            params: dict[str, object] = {
                "calendarId": cal_id,
                "singleEvents": True,
                "showDeleted": True,
                "maxResults": 2500,
            }
            if sync_token is not None:
                params["syncToken"] = sync_token
            else:
                if time_min is not None:
                    params["timeMin"] = time_min.isoformat()
                if time_max is not None:
                    params["timeMax"] = time_max.isoformat()
            if page_token is not None:
                params["pageToken"] = page_token
            result = self._execute(self._api().events().list(**params))
            for item in result.get("items", []):
                if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                    continue
                start_value = item.get("start")
                end_value = item.get("end")
                if not isinstance(start_value, dict):
                    start_value = item.get("originalStartTime")
                if not isinstance(end_value, dict):
                    end_value = None
                start_at, start_all_day = event_datetime(start_value, self.tz)
                end_at, end_all_day = event_datetime(end_value, self.tz)
                attendees = item.get("attendees", [])
                if not isinstance(attendees, list):
                    attendees = []
                self_attendee = next(
                    (
                        attendee
                        for attendee in attendees
                        if isinstance(attendee, dict) and attendee.get("self") is True
                    ),
                    {},
                )
                extended = item.get("extendedProperties")
                private = extended.get("private", {}) if isinstance(extended, dict) else {}
                if not isinstance(private, dict):
                    private = {}
                events.append(
                    CalendarEvent(
                        id=item["id"],
                        etag=item.get("etag"),
                        summary=str(item.get("summary", "")),
                        description=str(item.get("description", "")),
                        start_at=start_at,
                        end_at=end_at,
                        all_day=start_all_day or end_all_day,
                        transparency=str(item.get("transparency", "opaque")),
                        response_status=self_attendee.get("responseStatus"),
                        status=str(item.get("status", "confirmed")),
                        private={str(key): str(value) for key, value in private.items()},
                        recurring_event_id=(
                            str(item["recurringEventId"])
                            if isinstance(item.get("recurringEventId"), str)
                            else None
                        ),
                    )
                )
            page_token = result.get("nextPageToken")
            if not isinstance(page_token, str) or not page_token:
                token = result.get("nextSyncToken")
                next_sync_token = token if isinstance(token, str) else None
                break
        events.sort(
            key=lambda event: (
                event.start_at is None,
                event.start_at or datetime.max.replace(tzinfo=self.tz),
                event.id,
            )
        )
        return EventPage(tuple(events), next_sync_token)

    def insert_event(self, cal_id: str, ev: EventBody) -> EventRef:
        result = self._execute(
            self._api().events().insert(calendarId=cal_id, body=ev.as_google_json())
        )
        return EventRef(id=str(result["id"]), etag=result.get("etag"))

    def patch_event(self, cal_id: str, event_id: str, ev: EventBody) -> EventRef:
        result = self._execute(
            self._api()
            .events()
            .patch(
                calendarId=cal_id,
                eventId=event_id,
                body=ev.as_google_json(),
            )
        )
        return EventRef(id=str(result["id"]), etag=result.get("etag"))

    def delete_event(self, cal_id: str, event_id: str) -> None:
        try:
            self._execute(self._api().events().delete(calendarId=cal_id, eventId=event_id))
        except GoogleApiError as exc:
            if exc.status not in {404, 410}:
                raise

    def move_event(self, src_cal: str, event_id: str, dst_cal: str) -> EventRef:
        result = self._execute(
            self._api().events().move(calendarId=src_cal, eventId=event_id, destination=dst_cal)
        )
        return EventRef(id=str(result["id"]), etag=result.get("etag"))

    def watch_events(
        self,
        cal_id: str,
        *,
        channel_id: str,
        address: str,
        token: str,
        ttl_seconds: int,
    ) -> WatchHandle:
        """Open an ``events.watch`` channel and read the expiry Google chose."""
        body: dict[str, Any] = {
            "id": channel_id,
            "type": "web_hook",
            "address": address,
            "token": token,
            "params": {"ttl": str(ttl_seconds)},
        }
        result = self._execute(self._api().events().watch(calendarId=cal_id, body=body))
        resource_id = result.get("resourceId")
        if not resource_id:
            raise GoogleApiError(502, "Google did not return a channel resource id")
        return WatchHandle(
            channel_id=channel_id,
            resource_id=str(resource_id),
            expires_at=_channel_expiry(result, ttl_seconds),
        )

    def stop_channel(self, channel_id: str, resource_id: str) -> None:
        """Close a channel; 404 means Google already forgot it, which is success."""
        body = {"id": channel_id, "resourceId": resource_id}
        try:
            self._execute(self._api().channels().stop(body=body))
        except GoogleApiError as error:
            if error.status != CHANNEL_ALREADY_GONE:
                raise
