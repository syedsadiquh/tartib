"""Prayer-time reference values from the AlAdhan API, with a cross-check (IN-07, D-35).

The API is the reference. `solar.py` recomputes the same day in-house so PRY-8 can compare the
two: a disagreement larger than `drift_threshold_min` is flagged, never silently applied. An
outage degrades to the in-house values plus `PRAYER_TIMES_UNAVAILABLE`, so a computed prayer is
never left without a time and the evening is never moved without a trace.

The port is deliberately one method:

    times(days, cfg) -> dict[date, PrayerDay]

`PrayerDay` keeps the plan's `dict[str, datetime]` mapping and adds the `source`, the per-prayer
`drift_min` and the `flags` that steps 5-6 of IN-07 require from the same call (D-66).
"""

from __future__ import annotations

import time as time_module
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Protocol, runtime_checkable
from zoneinfo import ZoneInfo

import httpx

from scheduler.clock import now
from scheduler.seed.defaults import PRAYER_METHOD_ANGLES
from scheduler.services.settings_models import PrayerSettings

from .solar import solar_times

#: The six names kept from the API; Imsak/Midnight/thirds are ignored (IN-07 step 3).
PRAYER_TIME_NAMES: tuple[str, ...] = (
    "Fajr",
    "Sunrise",
    "Dhuhr",
    "Asr",
    "Sunset",
    "Maghrib",
    "Isha",
)

SOURCE_API = "api"
SOURCE_CACHE = "cache"
SOURCE_CROSSCHECK = "crosscheck"

FLAG_DRIFT = "PRAYER_DRIFT"
FLAG_DRIFT_UNVERIFIED = "PRAYER_DRIFT_UNVERIFIED"
FLAG_TIMES_UNAVAILABLE = "PRAYER_TIMES_UNAVAILABLE"
FLAG_LOCATION_MISSING = "PRAYER_LOCATION_MISSING"

#: Sent when the caller has no location yet; PRY-8 wants this visible, not guessed.
LOCATION_MESSAGE = "Set the prayer location before prayer times can be computed."


class PrayerTimesError(RuntimeError):
    """Base class for prayer-time failures; `code` is the flag the UI shows."""

    def __init__(self, message: str, code: str = "PRAYER_TIMES_ERROR") -> None:
        super().__init__(message)
        self.code = code


class PrayerTimesUnavailable(PrayerTimesError):
    """The API was unreachable or answered 5xx/429 — the cross-check takes over (step 6)."""


class PrayerTimesInvalid(PrayerTimesError):
    """The API answered with something we refuse to use — never a fallback, always an error.

    A response carrying the wrong year is a silently wrong prayer (D-35), so it must surface
    instead of being papered over with the in-house values.
    """


@dataclass(frozen=True)
class PrayerDay:
    """One day's six times, where they came from, and how they compare to the cross-check."""

    times: Mapping[str, datetime]
    source: str = SOURCE_API
    drift_min: Mapping[str, int] = field(default_factory=dict)
    flags: tuple[str, ...] = ()


@runtime_checkable
class PrayerTimes(Protocol):
    """The port every consumer depends on; `FrozenTimes` replaces it in tests."""

    def times(self, days: Iterable[date], cfg: PrayerSettings) -> dict[date, PrayerDay]: ...


def _method_angles(method_id: int) -> tuple[float, float | None, int | None] | None:
    """The method's documented angles, or None when we refuse to guess them."""
    return PRAYER_METHOD_ANGLES.get(method_id)


def _computed_names(cfg: PrayerSettings) -> set[str]:
    """The API's capitalised names for the prayers that are computed (PRY-8)."""
    names = {prayer.name.capitalize() for prayer in cfg.prayers if prayer.mode == "computed"}
    if "Jummah" in names:  # Jummah replaces Dhuhr on Fridays; the cross-check covers Dhuhr.
        names.discard("Jummah")
        names.add("Dhuhr")
    return names


def _school(cfg: PrayerSettings) -> int:
    return 1 if cfg.madhab == "hanafi" else 0


def _asr_shadow_factor(cfg: PrayerSettings) -> float:
    return 2.0 if cfg.madhab == "hanafi" else 1.0


def crosscheck_times(
    days: Iterable[date], cfg: PrayerSettings, tz: ZoneInfo
) -> dict[date, dict[str, datetime]]:
    """Recompute the requested days in-house (PRY-8's other half of the comparison)."""
    angles = _method_angles(cfg.method_id)
    if cfg.latitude is None or cfg.longitude is None:
        raise PrayerTimesError(LOCATION_MESSAGE, FLAG_LOCATION_MISSING)
    if angles is None:
        raise PrayerTimesError(
            f"No documented angles for AlAdhan method {cfg.method_id}.",
            FLAG_DRIFT_UNVERIFIED,
        )
    fajr_angle, isha_angle, isha_interval = angles
    return {
        day: solar_times(
            day,
            cfg.latitude,
            cfg.longitude,
            tz,
            fajr_angle=fajr_angle,
            isha_angle=isha_angle,
            isha_interval_min=isha_interval,
            asr_shadow_factor=_asr_shadow_factor(cfg),
        )
        for day in days
    }


def _drift(
    api_times: Mapping[str, datetime],
    reference: Mapping[str, datetime],
    names: Iterable[str],
    threshold_min: int,
) -> tuple[dict[str, int], set[str]]:
    """Per-prayer minute differences and the flags they raise (PRY-8)."""
    drift: dict[str, int] = {}
    flags: set[str] = set()
    for name in names:
        api = api_times.get(name)
        ref = reference.get(name)
        if api is None or ref is None:
            continue
        minutes = int(round(abs((api - ref).total_seconds()) / 60))
        drift[name] = minutes
        if minutes > threshold_min:
            flags.add(FLAG_DRIFT)
    return drift, flags


def _parse_iso(value: str, tz: ZoneInfo) -> datetime:
    """Parse an `iso8601=true` timing into the settings tz (AGENTS §6)."""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:  # pragma: no cover - defensive; the API always sends ISO
        raise PrayerTimesError(f"Unparseable timing {value!r}.") from exc
    if parsed.tzinfo is None:
        raise PrayerTimesError(f"Timing {value!r} arrived without an offset.")
    return parsed.astimezone(tz)


def _path_date(day: date) -> str:
    """AlAdhan reads `DD-MM-YYYY`; an ISO date silently returns the wrong year (D-35)."""
    return day.strftime("%d-%m-%Y")


def _month_chunks(days: Iterable[date]) -> list[tuple[date, date]]:
    """Split the requested days into one range per calendar month, in order."""
    ordered = sorted(set(days))
    chunks: list[tuple[date, date]] = []
    for day in ordered:
        if chunks and (chunks[-1][1].year, chunks[-1][1].month) == (day.year, day.month):
            chunks[-1] = (chunks[-1][0], day)
        else:
            chunks.append((day, day))
    return chunks


class AlAdhanTimes:
    """The AlAdhan client: one range call per month and config, in-process cache, then fallback."""

    def __init__(
        self,
        *,
        tz: ZoneInfo,
        base_url: str = "https://api.aladhan.com/v1",
        timeout: float = 5.0,
        retry_delay: float = 1.0,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] | None = None,
        today: Callable[[], date] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.tz = tz
        self.timeout = timeout
        self.retry_delay = retry_delay
        self._client = client
        self._sleep = sleep
        self._today = today or (lambda: now().astimezone(tz).date())
        self._cache: dict[tuple[Any, ...], dict[str, datetime]] = {}

    # --- port -------------------------------------------------------------------

    def times(self, days: Iterable[date], cfg: PrayerSettings) -> dict[date, PrayerDay]:
        """Return six times per requested day, from the API, the cache, or the cross-check."""
        requested = sorted(set(days))
        if not requested:
            return {}
        if cfg.latitude is None or cfg.longitude is None:
            raise PrayerTimesError(LOCATION_MESSAGE, FLAG_LOCATION_MISSING)
        self._prune()

        computed = _computed_names(cfg)
        result: dict[date, PrayerDay] = {}
        missing: list[date] = []
        for day in requested:
            cached = self._cache.get(self._key(day, cfg))
            if cached is None:
                missing.append(day)
            else:
                result[day] = self._day(day, cached, cfg, computed, SOURCE_CACHE)

        if missing:
            try:
                fetched = self._fetch(missing, cfg)
            except PrayerTimesUnavailable:
                return self._fallback(requested, cfg, computed, result)
            for day, times in fetched.items():
                self._cache[self._key(day, cfg)] = times
                result[day] = self._day(day, times, cfg, computed, SOURCE_API)
        return result

    # --- internals ---------------------------------------------------------------

    def _key(self, day: date, cfg: PrayerSettings) -> tuple[Any, ...]:
        return (
            day,
            cfg.latitude,
            cfg.longitude,
            cfg.method_id,
            cfg.madhab,
            str(self.tz),
        )

    def _prune(self) -> None:
        """Drop entries whose date has passed (IN-07 step 7)."""
        today = self._today()
        for key in [key for key in self._cache if key[0] < today]:
            del self._cache[key]

    def _day(
        self,
        day: date,
        times: Mapping[str, datetime],
        cfg: PrayerSettings,
        computed: set[str],
        source: str,
    ) -> PrayerDay:
        """Wrap one day's times with its source, drift and flags."""
        flags: set[str] = set()
        drift: dict[str, int] = {}
        if computed:
            try:
                reference = crosscheck_times([day], cfg, self.tz)
            except PrayerTimesError as exc:
                flags.add(exc.code)
            else:
                drift, drift_flags = _drift(
                    times,
                    reference[day],
                    [name for name in PRAYER_TIME_NAMES if name in computed],
                    cfg.drift_threshold_min,
                )
                flags |= drift_flags
        return PrayerDay(
            times=dict(times), source=source, drift_min=drift, flags=tuple(sorted(flags))
        )

    def _fallback(
        self,
        requested: list[date],
        cfg: PrayerSettings,
        computed: set[str],
        result: dict[date, PrayerDay],
    ) -> dict[date, PrayerDay]:
        """API down: use what we already have, then the in-house computation, always flagged."""
        try:
            reference = crosscheck_times(requested, cfg, self.tz)
        except PrayerTimesError as exc:
            raise PrayerTimesError(
                f"Prayer times unavailable: {exc}", FLAG_TIMES_UNAVAILABLE
            ) from exc
        for day in requested:
            cached = result.get(day)
            if cached is not None:
                # Keep what the cache already had; only the outage is news.
                result[day] = PrayerDay(
                    times=dict(cached.times),
                    source=cached.source,
                    drift_min=dict(cached.drift_min),
                    flags=tuple(sorted({*cached.flags, FLAG_TIMES_UNAVAILABLE})),
                )
                continue
            times = reference[day]
            drift, _flags = _drift(
                times, reference[day], PRAYER_TIME_NAMES, cfg.drift_threshold_min
            )
            flags = {FLAG_TIMES_UNAVAILABLE}
            if not computed:
                flags.add(FLAG_DRIFT_UNVERIFIED)
            result[day] = PrayerDay(
                times=dict(times),
                source=SOURCE_CROSSCHECK,
                drift_min=drift,
                flags=tuple(sorted(flags)),
            )
        return result

    def _fetch(self, days: list[date], cfg: PrayerSettings) -> dict[date, dict[str, datetime]]:
        """One request per calendar month; retry once, honour Retry-After on 429/503."""
        fetched: dict[date, dict[str, datetime]] = {}
        for start, end in _month_chunks(days):
            payload = self._request(start, end, cfg)
            rows = payload.get("data")
            if not isinstance(rows, list):
                raise PrayerTimesError("AlAdhan returned no calendar rows.")
            wanted = {day for day in days if start <= day <= end}
            seen: set[date] = set()
            for row in rows:
                day, times = self._parse_row(row, wanted)
                fetched[day] = times
                seen.add(day)
            if wanted - seen:
                missing = ", ".join(sorted(day.isoformat() for day in wanted - seen))
                raise PrayerTimesError(f"AlAdhan omitted {missing}.")
        return fetched

    def _parse_row(self, row: Any, wanted: set[date]) -> tuple[date, dict[str, datetime]]:
        """Validate one row's date against the request before trusting a single time."""
        try:
            gregorian = row["date"]["gregorian"]["date"]
            timings = row["timings"]
        except (KeyError, TypeError) as exc:
            raise PrayerTimesError("AlAdhan row is missing its date or timings.") from exc
        day = datetime.strptime(str(gregorian), "%d-%m-%Y").date()
        if day not in wanted:
            raise PrayerTimesError(
                f"AlAdhan answered {gregorian} for a request that did not include it."
            )
        times = {
            name: _parse_iso(str(timings[name]), self.tz)
            for name in PRAYER_TIME_NAMES
            if name in timings
        }
        if not times:
            raise PrayerTimesError(f"AlAdhan row for {gregorian} carried no prayer times.")
        for name, value in times.items():
            if value.astimezone(self.tz).date() != day:
                raise PrayerTimesError(
                    f"{name} on {gregorian} was {value.isoformat()}, which is not that date."
                )
        return day, times

    def _request(self, start: date, end: date, cfg: PrayerSettings) -> Any:
        """GET one range, retrying once; 429/503 honour Retry-After."""
        url = f"{self.base_url}/calendar/from/{_path_date(start)}/to/{_path_date(end)}"
        params = {
            "latitude": cfg.latitude,
            "longitude": cfg.longitude,
            "method": cfg.method_id,
            "school": _school(cfg),
            "timezonestring": str(self.tz),
            "iso8601": "true",
        }
        last: Exception | None = None
        for attempt in range(2):
            try:
                payload = self._get(url, params)
            except (httpx.HTTPError, PrayerTimesUnavailable) as exc:
                last = exc
            else:
                return payload
            if attempt == 0:
                self._wait(self.retry_delay)
        raise PrayerTimesUnavailable(f"AlAdhan request failed: {last}")

    def _get(self, url: str, params: Mapping[str, Any]) -> Any:
        client = self._client
        if client is None:
            with httpx.Client(timeout=self.timeout) as owned:
                return self._handle(owned.get(url, params=params))
        return self._handle(client.get(url, params=params))

    def _handle(self, response: httpx.Response) -> Any:
        """Reject anything but a 200 with AlAdhan's `code: 200` envelope."""
        if response.status_code in {429, 503}:
            retry_after = response.headers.get("Retry-After")
            if retry_after:
                try:
                    self._wait(float(retry_after))
                except ValueError:
                    self._wait(self.retry_delay)
            raise PrayerTimesUnavailable(f"AlAdhan asked to wait (HTTP {response.status_code}).")
        if response.status_code >= 500:
            raise PrayerTimesUnavailable(f"AlAdhan failed with HTTP {response.status_code}.")
        if response.status_code >= 400:
            raise PrayerTimesInvalid(f"AlAdhan rejected the request (HTTP {response.status_code}).")
        try:
            payload = response.json()
        except ValueError as exc:
            raise PrayerTimesError("AlAdhan answered with something other than JSON.") from exc
        if not isinstance(payload, dict) or payload.get("code") != 200:
            raise PrayerTimesError("AlAdhan answered with a non-OK envelope.")
        return payload

    def _wait(self, seconds: float) -> None:
        if self._sleep is not None:
            self._sleep(seconds)
        elif seconds > 0:
            time_module.sleep(seconds)


class FrozenTimes:
    """Recorded (or hand-written) times for tests; never touches the network."""

    def __init__(
        self,
        table: Mapping[date, Mapping[str, datetime]],
        *,
        flags: Iterable[str] = (),
        source: str = SOURCE_API,
    ) -> None:
        self._table = {day: dict(times) for day, times in table.items()}
        self._flags = tuple(flags)
        self._source = source

    def times(self, days: Iterable[date], cfg: PrayerSettings) -> dict[date, PrayerDay]:
        del cfg
        return {
            day: PrayerDay(
                times=dict(self._table[day]),
                source=self._source,
                flags=self._flags,
            )
            for day in days
            if day in self._table
        }


def day_window(today: date, days_ahead: int) -> list[date]:
    """The planning window IN-07 step 1 asks for: `planning_window_days + 7`."""
    return [today + timedelta(days=offset) for offset in range(days_ahead + 1)]
