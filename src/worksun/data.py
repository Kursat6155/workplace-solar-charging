"""Load the anonymous derived car-day and weather data."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ORIGIN = dt.date(2015, 1, 1)
DATA_DIR = Path(__file__).resolve().parent / "data"
CITIES = ("phoenix", "atlanta", "detroit")
SLOT_HOURS = 0.25
SLOTS_PER_DAY = 96
LOCAL_SHIFT_HOURS = 4.0


@dataclass(frozen=True)
class Stay:
    """One stay per car in a local car day; times are hours from local midnight."""

    arrival: np.ndarray
    departure: np.ndarray
    energy_kwh: np.ndarray
    power_kw: np.ndarray

    def __post_init__(self) -> None:
        for name in ("arrival", "departure", "energy_kwh", "power_kw"):
            value = np.asarray(getattr(self, name), dtype=np.float64)
            object.__setattr__(self, name, value)
        n = len(self.arrival)
        lengths = [len(getattr(self, name)) for name in ("departure", "energy_kwh", "power_kw")]
        if not all(length == n for length in lengths):
            raise ValueError("stay arrays must have the same length")
        if np.any(self.departure <= self.arrival):
            raise ValueError("each stay must have departure after arrival")
        if np.any(self.energy_kwh <= 0) or np.any(self.power_kw <= 0):
            raise ValueError("energy and plug power must be positive")

    def __len__(self) -> int:
        return len(self.arrival)

    def with_time_shift(self, hours: float) -> "Stay":
        return Stay(
            self.arrival + hours,
            self.departure + hours,
            self.energy_kwh.copy(),
            self.power_kw.copy(),
        )

    def with_power_factor(self, factor: float) -> "Stay":
        if factor <= 0:
            raise ValueError("power factor must be positive")
        own_average = self.energy_kwh / (self.departure - self.arrival)
        power = np.maximum(self.power_kw * factor, own_average)
        return Stay(
            self.arrival.copy(),
            self.departure.copy(),
            self.energy_kwh.copy(),
            power,
        )


@dataclass(frozen=True)
class CarDay:
    """Anonymous car day with recorded and joined until-5 pm stays."""

    date: dt.date
    weekday: int
    recorded: Stay
    until5: Stay


def _parse_date(value: str | dt.date) -> dt.date:
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValueError(f"invalid ISO date: {value!r}") from exc


def _until5_stay(group_ids: np.ndarray, stay: Stay, leave_hour: float = 17.0) -> Stay:
    keys = np.unique(group_ids)
    arrival = []
    departure = []
    energy = []
    power = []
    for key in keys:
        mask = group_ids == key
        a = float(stay.arrival[mask].min())
        b = float(stay.departure[mask].max())
        b = max(b, min(float(leave_hour), a + 9.0))
        e = float(stay.energy_kwh[mask].sum())
        p = float(stay.power_kw[mask].max())
        # Overlapping sessions of one account can make the summed energy exceed
        # the nominal plug capacity; keep the stay feasible at its own average.
        if b > a:
            p = max(p, e / (b - a))
        arrival.append(a)
        departure.append(b)
        energy.append(e)
        power.append(p)
    return Stay(
        np.asarray(arrival),
        np.asarray(departure),
        np.asarray(energy),
        np.asarray(power),
    )


def load_car_days(
    start_date: str | dt.date = "2015-07-27",
    end_date: str | dt.date = "2015-10-02",
    min_sessions: int = 15,
    leave_hour: float = 17.0,
    clock_shift: float = 0.0,
) -> list[CarDay]:
    """Return weekday car days in a local date window with enough sessions.

    The derived file stores cleaned, anonymous sessions and a per-day anonymous
    driver-group index.  Sessions of the same driver and local day are joined
    for the ``until5`` stay: first arrival, last departure, energies added,
    highest plug power, and departure at least min(leave_hour, arrival + 9 h).
    ``clock_shift`` moves the recorded times by that many hours before anything
    else, to test another reading of the time zone.
    """
    start = _parse_date(start_date)
    end = _parse_date(end_date)
    if end < start:
        raise ValueError("end_date must not be before start_date")
    if min_sessions < 1:
        raise ValueError("min_sessions must be at least 1")
    with np.load(DATA_DIR / "car_days.npz") as archive:
        ordinals = archive["date_ordinal"]
        arrival = archive["arrival"]
        departure = archive["departure"]
        energy = archive["energy_kwh"]
        power = archive["power_kw"]
        group = archive["driver_group"].astype(np.int64) + 1000 * ordinals.astype(np.int64)
    if clock_shift:
        moved = np.floor((arrival + clock_shift) / 24.0)
        ordinals = ordinals + moved.astype(np.int64)
        arrival = arrival + clock_shift - 24.0 * moved
        departure = departure + clock_shift - 24.0 * moved

    days: list[CarDay] = []
    for ordinal in sorted(set(int(v) for v in ordinals)):
        date = ORIGIN + dt.timedelta(days=ordinal)
        if date < start or date > end or date.weekday() >= 5:
            continue
        mask = ordinals == ordinal
        if int(mask.sum()) < min_sessions:
            continue
        order = np.argsort(arrival[mask], kind="stable")
        arr = arrival[mask][order]
        dep = departure[mask][order]
        en = energy[mask][order]
        pw = power[mask][order]
        grp = group[mask][order]
        recorded = Stay(arr, dep, en, pw)
        until5 = _until5_stay(grp, recorded, leave_hour=leave_hour)
        days.append(CarDay(date=date, weekday=date.weekday(), recorded=recorded, until5=until5))
    return days


def load_weather(city: str) -> dict[str, np.ndarray | float]:
    """Load hourly 2015 GMT weather for Phoenix, Atlanta or Detroit."""
    key = str(city).strip().lower()
    with np.load(DATA_DIR / "weather.npz", allow_pickle=False) as archive:
        names = [str(name) for name in archive["cities"]]
        if key not in names:
            raise ValueError(f"unknown city {city!r}; choose from {names}")
        index = names.index(key)
        return {
            "latitude": float(archive["latitude"][index]),
            "longitude": float(archive["longitude"][index]),
            "shortwave_wm2": archive["shortwave_wm2"][index].astype(np.float64),
            "diffuse_wm2": archive["diffuse_wm2"][index].astype(np.float64),
            "dni_wm2": archive["dni_wm2"][index].astype(np.float64),
            "temperature_c": archive["temperature_c"][index].astype(np.float64),
        }


def local_offset_hours(city: str, date: dt.date) -> float:
    """Local clock offset from UTC for the example cities on a 2015 date."""
    key = str(city).strip().lower()
    if key not in CITIES:
        raise ValueError(f"unknown city {city!r}; choose from {list(CITIES)}")
    if key == "phoenix":
        return -7.0
    if dt.date(2015, 3, 8) <= date <= dt.date(2015, 10, 31):
        return -4.0
    return -5.0
