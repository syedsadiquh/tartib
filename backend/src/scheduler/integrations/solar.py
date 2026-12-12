"""In-house NOAA solar computation — PRY-8's cross-check and the offline fallback.

Nothing here is a scheduling rule: these are astronomical formulas. The reference values come
from the AlAdhan API (D-35); this module exists so a disagreement with that API is visible
instead of silent, and so an outage still produces times.

Formulas follow NOAA's solar calculator: fractional year, equation of time, solar declination,
and the hour angle for a target altitude. Fajr and Isha use the method's depression angles,
Asr uses the shadow factor (1 for Shafi'i, 2 for Hanafi).
"""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

RAD = math.pi / 180.0
#: Standard refraction + solar radius for sunrise/sunset (NOAA's 90.833°).
SUNRISE_ALTITUDE_DEG = -0.833
MINUTES_PER_DAY = 1440.0


def _fractional_year(day: date, hour: float = 12.0) -> float:
    """NOAA's γ for the day, evaluated at local solar noon."""
    day_of_year = day.timetuple().tm_yday
    return 2.0 * math.pi / 365.0 * (day_of_year - 1 + (hour - 12.0) / 24.0)


def equation_of_time(day: date) -> float:
    """Equation of time in minutes (apparent minus mean solar time)."""
    gamma = _fractional_year(day)
    return 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )


def solar_declination(day: date) -> float:
    """Solar declination in radians."""
    gamma = _fractional_year(day)
    return (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma)
        + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma)
        + 0.00148 * math.sin(3 * gamma)
    )


def _hour_angle(altitude_deg: float, latitude: float, declination: float) -> float | None:
    """Hour angle in degrees for the sun at `altitude_deg`, or None when it never reaches it."""
    numerator = math.sin(altitude_deg * RAD) - math.sin(latitude * RAD) * math.sin(declination)
    cos_omega = numerator / (math.cos(latitude * RAD) * math.cos(declination))
    if cos_omega > 1.0 or cos_omega < -1.0:
        return None
    return math.degrees(math.acos(cos_omega))


def _solar_noon_minutes(day: date, longitude: float) -> float:
    """Minutes after UTC midnight of local solar noon."""
    return 720.0 - 4.0 * longitude - equation_of_time(day)


def _asr_altitude(latitude: float, declination: float, shadow_factor: float) -> float:
    """Sun altitude at which an object's shadow equals `shadow_factor` times its height."""
    return math.degrees(
        math.atan(1.0 / (shadow_factor + math.tan(abs(latitude - math.degrees(declination)) * RAD)))
    )


def _at(day: date, minutes_utc: float, tz: ZoneInfo) -> datetime:
    """Convert minutes-after-UTC-midnight into a tz-aware local datetime on `day`."""
    stamp = datetime.combine(day, time(0, 0), tzinfo=ZoneInfo("UTC")) + timedelta(
        minutes=minutes_utc
    )
    return stamp.astimezone(tz)


def solar_times(
    day: date,
    latitude: float,
    longitude: float,
    tz: ZoneInfo,
    *,
    fajr_angle: float,
    isha_angle: float | None,
    isha_interval_min: int | None = None,
    asr_shadow_factor: float = 1.0,
) -> dict[str, datetime]:
    """Compute Fajr, Sunrise, Dhuhr, Asr, Sunset, Maghrib and Isha for one day.

    Fajr and Isha come from the method's depression angles; a method that defines Isha as an
    interval after Maghrib (Umm al-Qura) passes `isha_interval_min` and no `isha_angle`.
    A day where the sun never reaches an angle (high latitudes) omits that name instead of
    inventing a time.
    """
    declination = solar_declination(day)
    noon = _solar_noon_minutes(day, longitude)
    times: dict[str, datetime] = {}

    sunrise_angle = _hour_angle(SUNRISE_ALTITUDE_DEG, latitude, declination)
    if sunrise_angle is not None:
        times["Sunrise"] = _at(day, noon - 4.0 * sunrise_angle, tz)
        times["Sunset"] = _at(day, noon + 4.0 * sunrise_angle, tz)
        times["Maghrib"] = times["Sunset"]
    times["Dhuhr"] = _at(day, noon, tz)

    asr_altitude = _asr_altitude(latitude, declination, asr_shadow_factor)
    asr_angle = _hour_angle(asr_altitude, latitude, declination)
    if asr_angle is not None:
        times["Asr"] = _at(day, noon + 4.0 * asr_angle, tz)

    fajr = _hour_angle(-abs(fajr_angle), latitude, declination)
    if fajr is not None:
        times["Fajr"] = _at(day, noon - 4.0 * fajr, tz)

    if isha_angle is not None:
        isha = _hour_angle(-abs(isha_angle), latitude, declination)
        if isha is not None:
            times["Isha"] = _at(day, noon + 4.0 * isha, tz)
    elif isha_interval_min is not None and "Maghrib" in times:
        times["Isha"] = times["Maghrib"] + timedelta(minutes=isha_interval_min)

    return times
