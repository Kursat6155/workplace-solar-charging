#!/usr/bin/env python3
"""Build the compact, anonymous derived data files used by worksun.

Usage:
    python tools/make_data.py PATH_TO_RAW_DATA

The raw directory must contain ev_workplace.csv and the three
openmeteo_{phoenix,atlanta,detroit}_2015.csv files.  The script writes
car_days.npz and weather.npz into src/worksun/data/.
"""

from __future__ import annotations

import csv
import datetime as dt
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ORIGIN = dt.date(2015, 1, 1)
CITIES = ("phoenix", "atlanta", "detroit")


def _read_raw_weather(path: Path) -> tuple[float, float, np.ndarray]:
    with path.open(newline="", encoding="utf-8") as handle:
        handle.readline()  # latitude,longitude,elevation,...
        meta = handle.readline().strip().split(",")
        handle.readline()  # blank line
        handle.readline()  # column names
        rows = [[float(value) for value in row[1:]] for row in csv.reader(handle) if row]
    lat = float(meta[0])
    lon = float(meta[1])
    array = np.asarray(rows, dtype=np.float64)
    if array.shape != (8760, 4):
        raise ValueError(f"unexpected weather shape in {path.name}: {array.shape}")
    return lat, lon, array


def build(raw_dir: Path, out_dir: Path) -> None:
    raw_csv = raw_dir / "ev_workplace.csv"
    sessions = []
    with raw_csv.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            energy = float(row["kwhTotal"])
            start = dt.datetime.strptime(row["created"], "%Y-%m-%d %H:%M:%S")
            end = dt.datetime.strptime(row["ended"], "%Y-%m-%d %H:%M:%S")
            stay = (end - start).total_seconds() / 3600.0
            avg = energy / stay if stay > 0 else float("inf")
            if energy <= 0.05 or stay <= 0.05 or stay > 14.0 or avg > 7.2:
                continue
            sessions.append(
                {
                    "energy": energy,
                    "start": start,
                    "end": end,
                    "stay": stay,
                    "avg": avg,
                    "user": row["userId"],
                }
            )

    by_user: dict[str, list[dict]] = defaultdict(list)
    for session in sessions:
        by_user[session["user"]].append(session)

    for session in sessions:
        qualifying = [s["avg"] for s in by_user[session["user"]] if s["stay"] >= 0.5]
        base = float(np.percentile(qualifying, 95)) if qualifying else session["avg"]
        nominal = 3.3 if base <= 3.6 else 6.6
        session["power"] = max(nominal, session["avg"])
        session["local_start"] = session["start"] - dt.timedelta(hours=4)
        session["local_end"] = session["end"] - dt.timedelta(hours=4)
        session["local_date"] = session["local_start"].date()

    # Anonymous driver-day group index within each local date.
    groups: dict[tuple[dt.date, str], int] = {}
    next_group: dict[dt.date, int] = defaultdict(int)
    rows = []
    for session in sessions:
        local_date = session["local_date"]
        key = (local_date, session["user"])
        if key not in groups:
            groups[key] = next_group[local_date]
            next_group[local_date] += 1
        midnight = dt.datetime.combine(local_date, dt.time())
        arrival = (session["local_start"] - midnight).total_seconds() / 3600.0
        departure = (session["local_end"] - midnight).total_seconds() / 3600.0
        rows.append(
            (
                (local_date - ORIGIN).days,
                arrival,
                departure,
                session["energy"],
                session["power"],
                groups[key],
            )
        )

    rows.sort(key=lambda item: (item[0], item[1], item[2], item[3], item[5]))
    car_data = np.asarray(rows, dtype=np.float64)
    np.savez_compressed(
        out_dir / "car_days.npz",
        date_ordinal=car_data[:, 0].astype(np.int16),
        arrival=car_data[:, 1],
        departure=car_data[:, 2],
        energy_kwh=car_data[:, 3],
        power_kw=car_data[:, 4],
        driver_group=car_data[:, 5].astype(np.int16),
    )

    lat = np.zeros(len(CITIES), dtype=np.float64)
    lon = np.zeros(len(CITIES), dtype=np.float64)
    weather = np.zeros((len(CITIES), 8760, 4), dtype=np.float64)
    for index, city in enumerate(CITIES):
        lat[index], lon[index], weather[index] = _read_raw_weather(
            raw_dir / f"openmeteo_{city}_2015.csv"
        )
    np.savez_compressed(
        out_dir / "weather.npz",
        cities=np.asarray(CITIES),
        latitude=lat,
        longitude=lon,
        shortwave_wm2=weather[:, :, 0],
        diffuse_wm2=weather[:, :, 1],
        dni_wm2=weather[:, :, 2],
        temperature_c=weather[:, :, 3],
    )

    total = sum(
        path.stat().st_size
        for path in (out_dir / "car_days.npz", out_dir / "weather.npz")
    )
    print(f"kept {len(sessions)} sessions; wrote data files ({total / 1024:.1f} KiB)")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    raw_dir = Path(args[0])
    if not raw_dir.is_dir():
        print(f"raw data directory not found: {raw_dir}", file=sys.stderr)
        return 2
    out_dir = Path(__file__).resolve().parents[1] / "src" / "worksun" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    build(raw_dir, out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
