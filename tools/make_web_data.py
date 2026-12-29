"""Build the compact browser data files under web/data.

The car days, weather and charging rules come from the Python model in
``src/worksun``.  The output contains only anonymous, rounded numbers:

* ``carDays.json``: the 49 selected weekdays with recorded and until-5 pm stays.
* ``solar_<city>.bin``: one little-endian uint16 file per city, kW per kWp
  times 10000 on the 15-minute UTC slots of 2015.
* ``best.json``: smallest daily grid peak with everyone full for all 261
  weekdays of 2015, with the same game-day clipping used by the page.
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

from worksun.data import CITIES, Stay, load_car_days, local_offset_hours  # noqa: E402
from worksun.optimize import day_min_peak  # noqa: E402
from worksun.solar import build_solar  # noqa: E402

WEB_DATA = ROOT / "web" / "data"
ORIGIN = dt.date(2015, 1, 1)
GAME_START = 5.0
GAME_END = 19.0
SUNNY_DATE = "2015-01-01"
CLOUDY_DATE = "2015-10-01"
MIXED_DATE = "2015-12-28"


def round_stay(stay: Stay) -> dict[str, list[float]]:
    """Round a stay to three decimals and keep every car feasible."""
    arr = np.round(stay.arrival, 3)
    dep = np.round(stay.departure, 3)
    energy = np.round(stay.energy_kwh, 3)
    power = np.round(stay.power_kw, 3)
    need = energy / np.maximum(dep - arr, 1e-9)
    power = np.maximum(power, np.ceil(need * 1000.0) / 1000.0)
    cars = [
        [float(arr[i]), float(dep[i]), float(energy[i]), float(power[i])]
        for i in range(len(arr))
    ]
    return {
        "arrival": arr,
        "departure": dep,
        "energy_kwh": energy,
        "power_kw": power,
        "cars": cars,
    }


def game_stay(stay: Stay) -> Stay:
    """Cars of the 5:00 to 19:00 game day; cars that leave later are left out."""
    arr = np.maximum(stay.arrival, GAME_START)
    dep = stay.departure
    keep = (dep <= GAME_END) & (dep - arr > 1e-6)
    arr = arr[keep]
    dep = dep[keep]
    energy = stay.energy_kwh[keep]
    power = stay.power_kw[keep]
    power = np.maximum(power, energy / (dep - arr))
    return Stay(arr, dep, energy, power)


def weekday_plan(days: list) -> list[dict]:
    """Map every 2015 weekday to a selected car day, as in the study."""
    pools: dict[int, list[int]] = {}
    for index, day in enumerate(days):
        pools.setdefault(day.weekday, []).append(index)
    plan = []
    for doy in range(365):
        date = ORIGIN + dt.timedelta(days=doy)
        if date.weekday() >= 5:
            continue
        pool = pools[date.weekday()]
        index = pool[(doy // 7) % len(pool)]
        plan.append({"date": date, "doy": doy, "day_index": index})
    return plan


def local_solar_rounded(city: str, date: dt.date, solar_u16: np.ndarray) -> np.ndarray:
    """Local 112-slot solar per kWp from the rounded uint16 year array."""
    doy = (date - ORIGIN).days
    offset = local_offset_hours(city, date)
    base = doy * 96 + int(round(-offset * 4.0))
    indices = base + np.arange(112)
    out = np.zeros(112, dtype=np.float64)
    ok = (indices >= 0) & (indices < len(solar_u16))
    out[ok] = solar_u16[indices[ok]].astype(np.float64) / 10000.0
    return out


def build_car_days() -> list:
    return load_car_days()


def main() -> int:
    WEB_DATA.mkdir(parents=True, exist_ok=True)
    days = build_car_days()
    car_records = []
    for day in days:
        recorded = round_stay(day.recorded)
        until5 = round_stay(day.until5)
        car_records.append(
            {
                "date": day.date.isoformat(),
                "weekday": day.weekday,
                "recorded": recorded["cars"],
                "until5": until5["cars"],
            }
        )
    car_path = WEB_DATA / "carDays.json"
    car_path.write_text(
        json.dumps({"days": car_records}, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )

    solar_files: dict[str, np.ndarray] = {}
    for city in CITIES:
        solar = np.maximum(build_solar(city), 0.0)
        values = np.round(solar * 10000.0).astype("<u2")
        solar_files[city] = values
        path = WEB_DATA / f"solar_{city}.bin"
        path.write_bytes(values.tobytes())

    plan = weekday_plan(days)
    best_entries = []
    for item in plan:
        date = item["date"]
        day = days[item["day_index"]]
        stay = game_stay(
            Stay(
                np.array([car[0] for car in car_records[item["day_index"]]["until5"]]),
                np.array([car[1] for car in car_records[item["day_index"]]["until5"]]),
                np.array([car[2] for car in car_records[item["day_index"]]["until5"]]),
                np.array([car[3] for car in car_records[item["day_index"]]["until5"]]),
            )
        )
        del day
        local = local_solar_rounded("atlanta", date, solar_files["atlanta"])
        peak = day_min_peak(stay, local, kwp=100.0)
        best_entries.append(
            {
                "date": date.isoformat(),
                "min_peak_kw": max(0.0, round(float(peak), 3)),
            }
        )
    best_path = WEB_DATA / "best.json"
    best_path.write_text(
        json.dumps(
            {
                "fixed_days": {
                    "sunny": SUNNY_DATE,
                    "mixed": MIXED_DATE,
                    "cloudy": CLOUDY_DATE,
                },
                "days": best_entries,
            },
            separators=(",", ":"),
        )
        + "\n",
        encoding="utf-8",
    )

    for path in sorted(WEB_DATA.iterdir()):
        print(f"{path.name}: {path.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
