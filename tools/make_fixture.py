"""Write reference curves for comparing the JavaScript and Python models.

The year cases come from the Python ``worksun`` package on the original data.
The day profiles use the same selected car day and raw solar model.  The game
case is an LP on the rounded browser data so that the JavaScript page can play
that exact constant peak.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

import worksun as ws  # noqa: E402
from worksun.data import Stay, load_car_days, local_offset_hours  # noqa: E402
from worksun.optimize import day_min_peak  # noqa: E402
from worksun.rules import N_SLOTS, simulate_day  # noqa: E402
from worksun.solar import solar_for_local_day  # noqa: E402

CITIES = ("phoenix", "atlanta", "detroit")
STAYS = ("recorded", "until5")
RULES = ("now", "wait", "steady")
KWP = 100.0
PROFILE_DATE = "2015-10-01"
FIXED_DATES = ("2015-01-01", "2015-12-28", "2015-10-01")


def _day_for_date(days: list, date: dt.date):
    pools: dict[int, list] = {}
    for day in days:
        pools.setdefault(day.weekday, []).append(day)
    pool = pools[date.weekday()]
    doy = (date - dt.date(2015, 1, 1)).days
    return pool[(doy // 7) % len(pool)]


def _profile() -> dict:
    days = load_car_days()
    date = dt.date.fromisoformat(PROFILE_DATE)
    day = _day_for_date(days, date)
    solar = solar_for_local_day("atlanta", date)
    profiles: dict[str, list[float]] = {}
    for rule in RULES:
        result = simulate_day(day.until5, solar, rule, kwp=KWP)
        profiles[rule] = [round(float(v), 4) for v in result.grid_power_kw[:96]]
    return {
        "date": PROFILE_DATE,
        "city": "atlanta",
        "stay": "until5",
        "kwp": KWP,
        "sun_kw": [round(float(v) * KWP, 4) for v in solar[:96]],
        "grid_kw": profiles,
    }


def _rounded_stay(cars: list) -> Stay:
    arr = np.array([car[0] for car in cars], dtype=np.float64)
    dep = np.array([car[1] for car in cars], dtype=np.float64)
    energy = np.array([car[2] for car in cars], dtype=np.float64)
    power = np.array([car[3] for car in cars], dtype=np.float64)
    return Stay(arr, dep, energy, power)


def _clip_game_stay(stay: Stay) -> Stay:
    arr = np.maximum(stay.arrival, 5.0)
    dep = stay.departure
    keep = (dep <= 19.0) & (dep - arr > 1e-6)
    arr = arr[keep]
    dep = dep[keep]
    energy = stay.energy_kwh[keep]
    power = stay.power_kw[keep]
    power = np.maximum(power, energy / (dep - arr))
    return Stay(arr, dep, energy, power)


def _local_solar_u16(date: dt.date, values: np.ndarray) -> np.ndarray:
    doy = (date - dt.date(2015, 1, 1)).days
    base = doy * 96 + int(round(-local_offset_hours("atlanta", date) * 4.0))
    indices = base + np.arange(N_SLOTS)
    out = np.zeros(N_SLOTS, dtype=np.float64)
    ok = (indices >= 0) & (indices < len(values))
    out[ok] = values[indices[ok]] / 10000.0
    return out


def _game_cases() -> dict:
    car_days = json.loads((ROOT / "web" / "data" / "carDays.json").read_text("utf-8"))
    days = [
        {
            "date": dt.date.fromisoformat(item["date"]),
            "weekday": item["weekday"],
            "until5": _rounded_stay(item["until5"]),
        }
        for item in car_days["days"]
    ]
    solar_values = np.frombuffer(
        (ROOT / "web" / "data" / "solar_atlanta.bin").read_bytes(), dtype="<u2"
    ).astype(np.float64)
    pools: dict[int, list] = {}
    for day in days:
        pools.setdefault(day["weekday"], []).append(day)
    best: dict[str, float] = {}
    for date_text in FIXED_DATES:
        date = dt.date.fromisoformat(date_text)
        doy = (date - dt.date(2015, 1, 1)).days
        day = pools[date.weekday()][(doy // 7) % len(pools[date.weekday()])]
        stay = _clip_game_stay(day["until5"])
        local = _local_solar_u16(date, solar_values)
        best[date_text] = max(0.0, round(float(day_min_peak(stay, local, kwp=KWP)), 4))
    return {"best_peak_kw": best}


def _rounded_year_cases() -> list[dict]:
    """Run the Python rules on the same rounded browser data as the page."""
    car_days = json.loads((ROOT / "web" / "data" / "carDays.json").read_text("utf-8"))
    days = []
    for item in car_days["days"]:
        days.append(
            {
                "date": dt.date.fromisoformat(item["date"]),
                "weekday": item["weekday"],
                "recorded": _rounded_stay(item["recorded"]),
                "until5": _rounded_stay(item["until5"]),
            }
        )
    solar_by_city = {}
    for city in CITIES:
        values = np.frombuffer(
            (ROOT / "web" / "data" / f"solar_{city}.bin").read_bytes(), dtype="<u2"
        ).astype(np.float64)
        solar_by_city[city] = values / 10000.0
    pools: dict[int, list] = {}
    for day in days:
        pools.setdefault(day["weekday"], []).append(day)
    cases = []
    for city in CITIES:
        solar = solar_by_city[city]
        for stay_kind in STAYS:
            for rule in RULES:
                grid_total = 0.0
                solar_total = 0.0
                car_total = 0.0
                year_peak = 0.0
                for doy in range(365):
                    date = dt.date(2015, 1, 1) + dt.timedelta(days=doy)
                    if date.weekday() >= 5:
                        continue
                    pool = pools[date.weekday()]
                    day = pool[(doy // 7) % len(pool)]
                    stay = day[stay_kind]
                    offset = local_offset_hours(city, date)
                    base = doy * 96 + int(round(-offset * 4.0))
                    indices = base + np.arange(N_SLOTS)
                    local = np.zeros(N_SLOTS, dtype=np.float64)
                    ok = (indices >= 0) & (indices < len(solar))
                    local[ok] = solar[indices[ok]]
                    result = simulate_day(stay, local, rule, kwp=KWP)
                    grid_total += result.grid_energy_kwh
                    solar_total += result.solar_energy_kwh
                    car_total += result.car_energy_kwh
                    year_peak = max(year_peak, float(result.grid_power_kw.max()))
                cases.append(
                    {
                        "city": city,
                        "stay": stay_kind,
                        "rule": rule,
                        "kwp": KWP,
                        "share": round(1.0 - grid_total / car_total, 6),
                        "peak_kw": round(year_peak, 6),
                        "grid_energy_kwh": round(grid_total, 6),
                        "solar_energy_kwh": round(solar_total, 6),
                        "car_energy_kwh": round(car_total, 6),
                    }
                )
    return cases


def build_fixture() -> dict:
    year = _rounded_year_cases()
    return {
        "kwp": KWP,
        "year": year,
        "profile": _profile(),
        "game": _game_cases(),
        "raw_reference": {
            "atlanta_until5_now_peak_kw": round(
                float(ws.run_year("atlanta", "until5", "now", kwp=KWP)["peak_kw"]), 4
            ),
            "atlanta_until5_steady_share": round(
                float(ws.run_year("atlanta", "until5", "steady", kwp=KWP)["share"]), 4
            ),
        },
    }


def main() -> int:
    fixture = build_fixture()
    out = ROOT / "tests_web" / "fixture.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(fixture, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out} ({len(fixture['year'])} year cases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
