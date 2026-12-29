"""Solar output per kWp on 15-minute UTC slots of 2015.

The model is a simple tilted-panel calculation: south-facing plane tilted
7 degrees, 14 % losses, a linear temperature coefficient, an isotropic sky
and ground reflection.  Hourly radiation is spread over the four slots of its
hour by the cosine of the solar zenith angle.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from .data import CITIES, SLOT_HOURS, SLOTS_PER_DAY, load_weather, local_offset_hours

YEAR_SLOTS = 365 * SLOTS_PER_DAY
DEFAULT_TILT_DEG = 7.0
LOSSES = 0.14
TEMP_COEFF = -0.004  # per K
GROUND_ALBEDO = 0.2


def build_solar(city: str, tilt_degrees: float = DEFAULT_TILT_DEG) -> np.ndarray:
    """Return 15-minute AC output in kW per kWp for 2015 UTC."""
    key = str(city).strip().lower()
    if key not in CITIES:
        raise ValueError(f"unknown city {city!r}; choose from {list(CITIES)}")
    if not np.isfinite(tilt_degrees) or tilt_degrees < 0 or tilt_degrees > 90:
        raise ValueError("tilt_degrees must be between 0 and 90")
    weather = load_weather(key)
    G_h = np.asarray(weather["shortwave_wm2"], dtype=np.float64)
    D_h = np.asarray(weather["diffuse_wm2"], dtype=np.float64)
    T_h = np.asarray(weather["temperature_c"], dtype=np.float64)
    lat = float(weather["latitude"])
    lon = float(weather["longitude"])

    k = np.arange(YEAR_SLOTS)
    hours = (k + 0.5) / 4.0
    doy = hours / 24.0 + 1.0
    B = 2.0 * np.pi * (doy - 81.0) / 364.0
    eot = 9.87 * np.sin(2.0 * B) - 7.53 * np.cos(B) - 1.5 * np.sin(B)
    decl = np.deg2rad(23.45 * np.sin(2.0 * np.pi * (284.0 + doy) / 365.0))

    hour_index = k // 4
    # The weather row stamped h is the mean of the hour before h.
    weather_hour = np.minimum(hour_index + 1, 8759)
    lat_r = np.deg2rad(lat)
    beta = np.deg2rad(tilt_degrees)
    solar_time = hours + eot / 60.0 + lon / 15.0
    omega = np.deg2rad(15.0 * (solar_time - 12.0))
    cosz = np.sin(lat_r) * np.sin(decl) + np.cos(lat_r) * np.cos(decl) * np.cos(omega)
    cosinc = (
        np.sin(decl) * np.sin(lat_r - beta)
        + np.cos(decl) * np.cos(lat_r - beta) * np.cos(omega)
    )
    cosinc = np.clip(cosinc, 0.0, 1.0)

    cz = np.clip(cosz, 0.0, None)
    cz4 = cz.reshape(-1, 4)
    mean_cz = cz4.mean(axis=1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(mean_cz > 0.0, cz4 / mean_cz, 0.0).reshape(-1)

    G = G_h[weather_hour] * ratio
    D = D_h[weather_hour] * ratio
    beam = np.where(
        cosz > 0.05,
        np.maximum(G - D, 0.0) * cosinc / np.maximum(cosz, 1e-9),
        0.0,
    )
    sky = D * (1.0 + np.cos(beta)) / 2.0
    ground = G * GROUND_ALBEDO * (1.0 - np.cos(beta)) / 2.0
    plane = beam + sky + ground
    cell = T_h[hour_index] + 25.0 * plane / 800.0
    dc = plane / 1000.0 * (1.0 - LOSSES) * (1.0 + TEMP_COEFF * (cell - 25.0))
    return np.maximum(dc, 0.0)


@lru_cache(maxsize=8)
def _default_solar(city: str) -> np.ndarray:
    return build_solar(city, DEFAULT_TILT_DEG)


def solar_year(city: str, tilt_degrees: float = DEFAULT_TILT_DEG) -> np.ndarray:
    """Return the solar array with caching for the default tilt."""
    if tilt_degrees == DEFAULT_TILT_DEG:
        return _default_solar(str(city).strip().lower())
    return build_solar(city, tilt_degrees)


def solar_yearly_kwh(city: str, tilt_degrees: float = DEFAULT_TILT_DEG) -> float:
    """Yearly energy in kWh per kWp."""
    return float(solar_year(city, tilt_degrees).sum() * SLOT_HOURS)


def solar_for_local_day(
    city: str,
    date,
    n_slots: int = 112,
    tilt_degrees: float = DEFAULT_TILT_DEG,
    offset_hours: float | None = None,
) -> np.ndarray:
    """Solar per kWp on local slots from midnight of a 2015 local date.

    The returned array has ``n_slots`` entries; the first 96 cover the local
    day and the extra entries are the buffer used by the rule solver.
    """
    import datetime as dt

    if not hasattr(date, "year"):
        date = dt.date.fromisoformat(str(date))
    if date.year != 2015:
        raise ValueError("only 2015 dates are available")
    doy = (date - dt.date(2015, 1, 1)).days
    offset = local_offset_hours(city, date) if offset_hours is None else float(offset_hours)
    solar = solar_year(city, tilt_degrees)
    base = doy * SLOTS_PER_DAY + int(round(-offset * 4.0))
    indices = base + np.arange(n_slots)
    out = np.zeros(n_slots, dtype=np.float64)
    ok = (indices >= 0) & (indices < YEAR_SLOTS)
    out[ok] = solar[indices[ok]]
    return out
