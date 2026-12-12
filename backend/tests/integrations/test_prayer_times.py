"""IN-07: AlAdhan client, range batching, date validation, drift guard and fallback.

Every response comes from a file under `tests/fixtures/aladhan/`, recorded from the live API on
2026-12-12 with the exact query the client sends (Kolkata, method 1, school 1, `iso8601=true`).
No test touches the network.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from scheduler.integrations import prayer_times
from scheduler.integrations.prayer_times import (
    FLAG_DRIFT,
    FLAG_DRIFT_UNVERIFIED,
    FLAG_LOCATION_MISSING,
    FLAG_TIMES_UNAVAILABLE,
    SOURCE_API,
    SOURCE_CACHE,
    SOURCE_CROSSCHECK,
    AlAdhanTimes,
    FrozenTimes,
    PrayerTimesError,
    crosscheck_times,
)
from scheduler.integrations.solar import solar_times
from scheduler.seed import defaults as D
from scheduler.services.settings_models import PrayerConfig, PrayerSettings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "aladhan"
TZ = ZoneInfo("Asia/Kolkata")


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _settings(
    *, computed: tuple[str, ...] = (), all_fixed: bool = False, **overrides
) -> PrayerSettings:
    """Prayer settings with the defaults, optionally switching prayers to `computed`."""
    prayers = []
    for prayer in D.prayers_default():
        if prayer["name"] in computed or (all_fixed and prayer["mode"] == "computed"):
            prayer.update({"mode": "computed", "fixed_time": None})
        if all_fixed:
            prayer.update(
                {
                    "mode": "fixed",
                    "fixed_time": D.PRAYER_DEFAULTS[0]["fixed_time"],
                    "computed_offset_min": 0,
                }
            )
        prayers.append(PrayerConfig(**prayer))
    values = {"latitude": 22.5726, "longitude": 88.3639, "prayers": prayers}
    values.update(overrides)
    return PrayerSettings(**values)


def _slice(payload: dict, request: httpx.Request) -> dict:
    """Return only the recorded rows the request asked for — the API's own behaviour."""
    parts = request.url.path.rsplit("/", 4)[-3:]
    start = datetime.strptime(parts[0], "%d-%m-%Y").date()
    end = datetime.strptime(parts[2], "%d-%m-%Y").date()
    rows = [
        row
        for row in payload["data"]
        if start <= datetime.strptime(row["date"]["gregorian"]["date"], "%d-%m-%Y").date() <= end
    ]
    return {**payload, "data": rows}


def _serve(payload: dict, calls: list[httpx.Request] | None = None) -> httpx.MockTransport:
    """A transport that answers with the recorded rows of the requested range."""

    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        return httpx.Response(200, json=_slice(payload, request))

    return httpx.MockTransport(handler)


def _client(
    transport: httpx.MockTransport,
    *,
    today: Callable[[], date] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> AlAdhanTimes:
    return AlAdhanTimes(
        tz=TZ,
        client=httpx.Client(transport=transport),
        today=today or (lambda: date(2026, 12, 12)),
        sleep=sleep or (lambda _seconds: None),
    )


def test_kolkata_fixture_parses_to_tz_aware_times() -> None:
    """IN-07 step 2-3: the three recorded days parse with the settings offset."""
    payload = _fixture("kolkata_2026-12-12_3d.json")
    days = [date(2026, 12, 12), date(2026, 12, 13), date(2026, 12, 14)]
    client = _client(_serve(payload))

    result = client.times(days, _settings())

    assert sorted(result) == days
    for day, prayer_day in result.items():
        assert prayer_day.source == SOURCE_API
        assert prayer_day.flags == ()
        assert set(prayer_day.times) == set(prayer_times.PRAYER_TIME_NAMES)
        for value in prayer_day.times.values():
            assert value.tzinfo is not None
            assert value.astimezone(TZ).date() == day

    first = result[date(2026, 12, 12)].times
    assert first["Fajr"].strftime("%H:%M") == "04:47"
    assert first["Dhuhr"].strftime("%H:%M") == "11:30"
    assert first["Asr"].strftime("%H:%M") == "15:18"  # school=1 → Hanafi
    assert first["Isha"].strftime("%H:%M") == "18:13"
    # Imsak/Midnight/thirds are dropped.
    assert "Imsak" not in first


def test_iso_dated_response_is_rejected_not_parsed() -> None:
    """D-35: the live API answers an ISO-dated request with a different year."""
    recorded = _fixture("iso_dated_request_wrong_year.json")
    timings = recorded["data"]["timings"]
    assert timings["Fajr"].startswith("2012-12-12")
    payload = {
        "code": 200,
        "status": "OK",
        "data": [{"timings": timings, "date": {"gregorian": {"date": "12-12-2012"}}}],
    }
    client = _client(httpx.MockTransport(lambda request: httpx.Response(200, json=payload)))

    with pytest.raises(PrayerTimesError) as error:
        client.times([date(2026, 12, 12)], _settings())

    assert error.value.code != FLAG_TIMES_UNAVAILABLE


def test_request_path_dates_are_dd_mm_yyyy_and_one_call_per_month() -> None:
    """IN-07 step 1-2: the path format the API actually accepts, batched per month."""
    december_calls: list[httpx.Request] = []
    december = _fixture("kolkata_2026-12-12_3d.json")
    client = _client(_serve(december, december_calls))

    client.times([date(2026, 12, 12), date(2026, 12, 13), date(2026, 12, 14)], _settings())

    assert len(december_calls) == 1
    url = december_calls[0].url
    assert url.path == "/v1/calendar/from/12-12-2026/to/14-12-2026"
    assert url.params["iso8601"] == "true"
    assert url.params["school"] == "1"
    assert url.params["method"] == "1"
    assert url.params["timezonestring"] == "Asia/Kolkata"


def test_one_call_per_calendar_month() -> None:
    """A window that crosses a month boundary makes exactly two requests."""
    calls: list[httpx.Request] = []
    first = _fixture("kolkata_2026-12-12_3d.json")
    second = _fixture("kolkata_2027-01-02_2d.json")

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        payload = first if request.url.path.endswith("14-12-2026") else second
        return httpx.Response(200, json=_slice(payload, request))

    result = _client(httpx.MockTransport(handler)).times(
        [date(2026, 12, 14), date(2027, 1, 2), date(2027, 1, 3)], _settings()
    )

    assert len(calls) == 2
    assert sorted(result) == [date(2026, 12, 14), date(2027, 1, 2), date(2027, 1, 3)]


def test_cached_days_do_not_hit_the_api_again() -> None:
    calls: list[httpx.Request] = []
    payload = _fixture("kolkata_2026-12-12_3d.json")
    client = _client(_serve(payload, calls))

    client.times([date(2026, 12, 12)], _settings())
    second = client.times([date(2026, 12, 12)], _settings())

    assert len(calls) == 1
    assert second[date(2026, 12, 12)].source == SOURCE_CACHE


def test_api_failure_falls_back_to_the_crosscheck_and_flags_it() -> None:
    """IN-07 step 6: a 500 degrades to the in-house values with a visible flag."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"code": 500, "status": "SERVER_ERROR"})

    client = _client(httpx.MockTransport(handler))

    result = client.times([date(2026, 12, 12)], _settings())

    day = result[date(2026, 12, 12)]
    assert day.source == SOURCE_CROSSCHECK
    assert FLAG_TIMES_UNAVAILABLE in day.flags
    assert day.times["Fajr"].astimezone(TZ).strftime("%H:%M") == "04:47"
    assert day.times["Isha"].astimezone(TZ).strftime("%H:%M") == "18:13"


def test_failure_with_a_cached_day_keeps_the_cache_and_adds_the_flag() -> None:
    payload = _fixture("kolkata_2026-12-12_3d.json")
    calls: list[httpx.Request] = []
    client = _client(_serve(payload, calls))
    client.times([date(2026, 12, 12)], _settings())

    def failing(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(503, headers={"Retry-After": "2"})

    client._client = httpx.Client(transport=httpx.MockTransport(failing))
    waits: list[float] = []
    client._sleep = waits.append

    result = client.times([date(2026, 12, 12), date(2026, 12, 13)], _settings())

    assert result[date(2026, 12, 12)].source == SOURCE_CACHE
    assert FLAG_TIMES_UNAVAILABLE in result[date(2026, 12, 12)].flags
    assert result[date(2026, 12, 13)].source == SOURCE_CROSSCHECK
    assert 2.0 in waits  # Retry-After honoured


def test_drift_beyond_the_threshold_is_flagged() -> None:
    """PRY-8: a longitude that no longer matches the reference raises PRAYER_DRIFT."""
    payload = _fixture("kolkata_2026-12-12_3d.json")
    client = _client(_serve(payload))
    cfg = _settings(computed=("fajr",), longitude=88.3639 + 5.0)

    day = client.times([date(2026, 12, 12)], cfg)[date(2026, 12, 12)]

    assert day.source == SOURCE_API
    assert day.drift_min["Fajr"] > cfg.drift_threshold_min
    assert FLAG_DRIFT in day.flags


def test_default_settings_crosscheck_only_the_computed_prayer() -> None:
    """Only `maghrib` is computed by default, so only it carries a drift number."""
    payload = _fixture("kolkata_2026-12-12_3d.json")
    client = _client(_serve(payload))

    day = client.times([date(2026, 12, 12)], _settings())[date(2026, 12, 12)]

    assert set(day.drift_min) == {"Maghrib"}
    assert day.drift_min["Maghrib"] <= 2
    assert day.flags == ()


def test_all_fixed_prayers_carry_no_drift_flag() -> None:
    payload = _fixture("kolkata_2026-12-12_3d.json")
    client = _client(_serve(payload))

    day = client.times([date(2026, 12, 12)], _settings(all_fixed=True))[date(2026, 12, 12)]

    assert day.drift_min == {}
    assert day.flags == ()


def test_unknown_method_has_no_crosscheck_and_says_so() -> None:
    payload = _fixture("kolkata_2026-12-12_3d.json")
    client = _client(_serve(payload))
    cfg = _settings(computed=("fajr",), method_id=6)

    day = client.times([date(2026, 12, 12)], cfg)[date(2026, 12, 12)]

    assert day.source == SOURCE_API
    assert day.drift_min == {}
    assert FLAG_DRIFT_UNVERIFIED in day.flags


def test_missing_location_makes_no_request() -> None:
    calls: list[httpx.Request] = []
    client = _client(_serve(_fixture("kolkata_2026-12-12_3d.json"), calls))

    with pytest.raises(PrayerTimesError) as error:
        client.times([date(2026, 12, 12)], _settings(latitude=None, longitude=None))

    assert error.value.code == FLAG_LOCATION_MISSING
    assert calls == []


def test_crosscheck_matches_the_api_within_a_minute_or_two() -> None:
    """The in-house NOAA values are the fallback, so they must be close to the reference."""
    cfg = _settings()
    reference = crosscheck_times([date(2026, 12, 12)], cfg, TZ)[date(2026, 12, 12)]
    recorded = _fixture("kolkata_2026-12-12_3d.json")["data"][0]["timings"]

    for name in ("Fajr", "Dhuhr", "Maghrib", "Isha"):
        api = datetime.fromisoformat(recorded[name])
        delta = abs((api - reference[name]).total_seconds()) / 60
        assert delta <= 2, f"{name} drifted {delta} minutes"


def test_polar_day_omits_times_instead_of_inventing_them() -> None:
    """High latitude: an angle the sun never reaches is omitted, never guessed."""
    times = solar_times(
        date(2026, 6, 21),
        78.2,
        15.6,
        ZoneInfo("Europe/Oslo"),
        fajr_angle=18.0,
        isha_angle=18.0,
    )

    assert "Fajr" not in times
    assert "Isha" not in times
    assert "Dhuhr" in times


def test_frozen_times_is_a_port_implementation() -> None:
    table = {
        date(2026, 12, 12): {
            "Fajr": datetime(2026, 12, 12, 4, 47, tzinfo=TZ),
            "Dhuhr": datetime(2026, 12, 12, 11, 30, tzinfo=TZ),
        }
    }
    port: prayer_times.PrayerTimes = FrozenTimes(table, flags=(FLAG_TIMES_UNAVAILABLE,))

    result = port.times([date(2026, 12, 12), date(2026, 12, 13)], _settings())

    assert sorted(result) == [date(2026, 12, 12)]
    assert result[date(2026, 12, 12)].source == SOURCE_API
    assert result[date(2026, 12, 12)].flags == (FLAG_TIMES_UNAVAILABLE,)


def test_day_window_covers_planning_days_plus_a_week() -> None:
    days = prayer_times.day_window(date(2026, 12, 12), 7)

    assert len(days) == 8
    assert days[0] == date(2026, 12, 12)
    assert days[-1] == date(2026, 12, 19)
