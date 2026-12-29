"""Deterministic study runs, parallelised over at most four processes."""

from __future__ import annotations

import datetime as dt
import multiprocessing as mp
from functools import lru_cache

import numpy as np

from .data import CITIES, load_car_days, local_offset_hours
from .rules import N_SLOTS, VALID_RULES, simulate_day
from .solar import YEAR_SLOTS, build_solar, solar_for_local_day, solar_yearly_kwh

CITY_ORDER = ("phoenix", "atlanta", "detroit")
STAYS = ("recorded", "until5")
SIZES = (0.0, 50.0, 100.0, 150.0, 200.0)
BASE_START = "2015-07-27"
BASE_END = "2015-10-02"


@lru_cache(maxsize=16)
def _solar_with_options(city: str, tilt_degrees: float, clouds: bool) -> np.ndarray:
    solar = build_solar(city, tilt_degrees)
    if clouds:
        rng = np.random.default_rng(1)
        factors = rng.choice(np.array([0.5, 1.5]), size=YEAR_SLOTS)
        solar = solar * factors
    return solar


def _prepared_stays(
    days: list,
    stay_kind: str,
    power_factor: float = 1.0,
) -> list:
    out = []
    for day in days:
        stay = day.recorded if stay_kind == "recorded" else day.until5
        if power_factor != 1.0:
            stay = stay.with_power_factor(power_factor)
        out.append(stay)
    return out


def _run_year_task(task: dict) -> dict:
    city = task["city"]
    stay_kind = task["stay"]
    rule = task["rule"]
    kwp = float(task["kwp"])
    tilt = float(task.get("tilt", 7.0))
    clouds = bool(task.get("clouds", False))
    start = task.get("start", BASE_START)
    end = task.get("end", BASE_END)
    leave_hour = float(task.get("leave_hour", 17.0))
    power_factor = float(task.get("power_factor", 1.0))
    car_shift = float(task.get("car_shift", 0.0))
    rotation = int(task.get("rotation", 0))
    want_daily = bool(task.get("daily", False))

    days = load_car_days(start, end, leave_hour=leave_hour, clock_shift=car_shift)
    if not days:
        raise ValueError("no car days selected")
    stays = _prepared_stays(days, stay_kind, power_factor)
    pools: dict[int, list[int]] = {}
    for index, day in enumerate(days):
        pools.setdefault(day.weekday, []).append(index)
    for weekday, pool in list(pools.items()):
        if rotation:
            r = rotation % len(pool)
            pools[weekday] = pool[r:] + pool[:r]

    solar = _solar_with_options(city, tilt, clouds)
    grid_total = 0.0
    solar_total = 0.0
    car_total = 0.0
    year_peak = 0.0
    daily_peaks = []
    daily_records = []

    for doy in range(365):
        date = dt.date(2015, 1, 1) + dt.timedelta(days=doy)
        weekday = date.weekday()
        if weekday >= 5:
            continue
        pool = pools.get(weekday)
        if not pool:
            raise ValueError("car-day pool is empty for one weekday")
        index = pool[(doy // 7) % len(pool)]
        stay = stays[index]
        offset = local_offset_hours(city, date)
        base = doy * 96 + int(round(-offset * 4.0))
        indices = base + np.arange(N_SLOTS)
        local = np.zeros(N_SLOTS, dtype=np.float64)
        ok = (indices >= 0) & (indices < len(solar))
        local[ok] = solar[indices[ok]]
        result = simulate_day(stay, local, rule, kwp=kwp)
        grid_total += result.grid_energy_kwh
        solar_total += result.solar_energy_kwh
        car_total += result.car_energy_kwh
        peak = float(result.grid_power_kw.max()) if len(result.grid_power_kw) else 0.0
        year_peak = max(year_peak, peak)
        daily_peaks.append(peak)
        if want_daily:
            daily_records.append(
                {
                    "date": date.isoformat(),
                    "doy": doy,
                    "grid_energy_kwh": result.grid_energy_kwh,
                    "car_energy_kwh": result.car_energy_kwh,
                    "peak_kw": peak,
                }
            )

    share = 1.0 - grid_total / car_total if car_total > 0 else 0.0
    p95 = float(np.percentile(daily_peaks, 95)) if daily_peaks else 0.0
    out = {
        "city": city,
        "stay": stay_kind,
        "rule": rule,
        "kwp": kwp,
        "share": float(share),
        "peak_kw": float(year_peak),
        "p95_kw": p95,
        "grid_energy_kwh": float(grid_total),
        "solar_energy_kwh": float(solar_total),
        "car_energy_kwh": float(car_total),
    }
    for key in (
        "variant",
        "tilt",
        "clouds",
        "start",
        "end",
        "leave_hour",
        "power_factor",
        "car_shift",
        "rotation",
    ):
        if key in task:
            out[key] = task[key]
    if want_daily:
        out["daily"] = daily_records
    return out


def _run_task(task: dict) -> dict:
    return _run_year_task(task)


def _best_task(task: dict) -> dict:
    from .optimize import best_possible_year

    city = task["city"]
    stay = task["stay"]
    kwp = float(task["kwp"])
    days = load_car_days(BASE_START, BASE_END)
    result = best_possible_year(city, days, stay, kwp=kwp)
    result.update({"city": city, "stay": stay, "kwp": kwp})
    return result


def _pool_map(tasks: list[dict], func, processes: int = 4) -> list[dict]:
    if not tasks:
        return []
    nproc = max(1, min(int(processes), 4, len(tasks)))
    if nproc == 1:
        return [func(task) for task in tasks]
    try:
        context = mp.get_context("fork")
    except ValueError:
        context = mp.get_context()
    with context.Pool(processes=nproc) as pool:
        return pool.map(func, tasks)


def run_year(
    city: str,
    stay: str,
    rule: str,
    kwp: float = 100.0,
    *,
    tilt: float = 7.0,
    clouds: bool = False,
    start: str = BASE_START,
    end: str = BASE_END,
    leave_hour: float = 17.0,
    power_factor: float = 1.0,
    car_shift: float = 0.0,
    rotation: int = 0,
) -> dict:
    """Run one year simulation synchronously and return unrounded results."""
    if str(city).strip().lower() not in CITIES:
        raise ValueError(f"unknown city {city!r}; choose from {list(CITIES)}")
    if stay not in STAYS:
        raise ValueError(f"unknown stay {stay!r}; choose from {list(STAYS)}")
    if rule not in VALID_RULES:
        raise ValueError(f"unknown rule {rule!r}; choose from {list(VALID_RULES)}")
    if not np.isfinite(kwp) or kwp < 0:
        raise ValueError("kwp must be a non-negative number")
    task = {
        "city": str(city).strip().lower(),
        "stay": stay,
        "rule": rule,
        "kwp": float(kwp),
        "tilt": float(tilt),
        "clouds": bool(clouds),
        "start": start,
        "end": end,
        "leave_hour": float(leave_hour),
        "power_factor": float(power_factor),
        "car_shift": float(car_shift),
        "rotation": int(rotation),
    }
    return _run_year_task(task)


def _round_share(value: float) -> float:
    return round(float(value), 3)


def _round_kw(value: float) -> float:
    return round(float(value), 1)


def _day_profile(
    city: str,
    stay_kind: str,
    date: dt.date,
    day: object,
    kwp: float = 100.0,
) -> dict:
    stay = day.recorded if stay_kind == "recorded" else day.until5
    solar_slots = solar_for_local_day(city, date)
    profiles = {}
    for rule in VALID_RULES:
        result = simulate_day(stay, solar_slots, rule, kwp=kwp)
        profiles[rule] = [round(float(v), 2) for v in result.grid_power_kw[:96]]
    profiles["sun_kw"] = [round(float(v) * kwp, 2) for v in solar_slots[:96]]
    profiles["date"] = date.isoformat()
    return profiles


def run_study(processes: int = 4, verbose: bool = True) -> dict:
    """Run the full study and return the rounded, sorted result dictionary."""
    tasks: list[dict] = []
    for city in CITY_ORDER:
        for stay in STAYS:
            for rule in VALID_RULES:
                for kwp in SIZES:
                    task = {
                        "city": city,
                        "stay": stay,
                        "rule": rule,
                        "kwp": kwp,
                    }
                    if city == "atlanta" and stay == "until5" and kwp == 100.0:
                        task["daily"] = True
                    tasks.append(task)
    raw_results = _pool_map(tasks, _run_task, processes=processes)

    table = []
    daily_index: dict[str, list[dict]] = {}
    for result in raw_results:
        row = {
            "city": result["city"],
            "stay": result["stay"],
            "rule": result["rule"],
            "kwp": result["kwp"],
            "share": _round_share(result["share"]),
            "peak_kw": _round_kw(result["peak_kw"]),
            "p95_kw": _round_kw(result["p95_kw"]),
        }
        table.append(row)
        if "daily" in result:
            daily_index[result["rule"]] = result["daily"]
    table.sort(
        key=lambda r: (
            CITY_ORDER.index(r["city"]),
            STAYS.index(r["stay"]),
            VALID_RULES.index(r["rule"]),
            r["kwp"],
        )
    )

    best_tasks = [
        {"city": city, "stay": stay, "kwp": 100.0}
        for city in CITY_ORDER
        for stay in STAYS
    ]
    best_raw = _pool_map(best_tasks, _best_task, processes=processes)
    best_possible = []
    for result in sorted(
        best_raw,
        key=lambda r: (CITY_ORDER.index(r["city"]), STAYS.index(r["stay"])),
    ):
        best_possible.append(
            {
                "city": result["city"],
                "stay": result["stay"],
                "kwp": 100.0,
                "min_peak_kw": _round_kw(result["min_peak_kw"]),
                "share": _round_share(result["share"]),
                "grid_energy_kwh": round(result["grid_energy_kwh"], 1),
            }
        )

    base_atlanta = {
        (r["stay"], r["rule"], r["kwp"]): r
        for r in raw_results
        if r["city"] == "atlanta" and r["kwp"] == 100.0
    }
    car_energy_year = base_atlanta[("recorded", "now", 100.0)]["car_energy_kwh"]

    # Months: solar share and peak, Atlanta, until5.
    months = []
    for month in range(1, 13):
        entry = {"month": month}
        for rule in VALID_RULES:
            daily = daily_index[rule]
            sel = [rec for rec in daily if dt.date.fromisoformat(rec["date"]).month == month]
            if not sel:
                entry[rule] = {"share": 0.0, "peak_kw": 0.0}
                continue
            car = sum(rec["car_energy_kwh"] for rec in sel)
            grid = sum(rec["grid_energy_kwh"] for rec in sel)
            entry[rule] = {
                "share": _round_share(1.0 - grid / car),
                "peak_kw": _round_kw(max(rec["peak_kw"] for rec in sel)),
            }
        months.append(entry)

    # Cloudy day is the Atlanta until5 day with the highest wait peak.
    wait_daily = daily_index["wait"]
    cloudy_rec = max(wait_daily, key=lambda rec: (rec["peak_kw"], -rec["doy"]))
    sunny_rec = min(wait_daily, key=lambda rec: (rec["peak_kw"], rec["doy"]))
    atlanta_days = load_car_days(BASE_START, BASE_END)
    pools = {}
    for index, day in enumerate(atlanta_days):
        pools.setdefault(day.weekday, []).append(index)

    def day_for_doy(doy: int):
        date = dt.date(2015, 1, 1) + dt.timedelta(days=doy)
        pool = pools[date.weekday()]
        return date, atlanta_days[pool[(doy // 7) % len(pool)]]

    cloudy_date, cloudy_day = day_for_doy(cloudy_rec["doy"])
    sunny_date, sunny_day = day_for_doy(sunny_rec["doy"])
    cloudy_profile = _day_profile("atlanta", "until5", cloudy_date, cloudy_day, 100.0)
    sunny_profile = _day_profile("atlanta", "until5", sunny_date, sunny_day, 100.0)

    # Sensitivity at Atlanta, both stays, 100 kWp.
    variants = [
        {"variant": "clock_utc-5", "car_shift": -1.0},
        {"variant": "clock_utc-6", "car_shift": -2.0},
        {"variant": "times_read_as_local", "car_shift": 4.0},
        {"variant": "tilt_25", "tilt": 25.0},
        {"variant": "plug_power_x1.25", "power_factor": 1.25},
        {"variant": "plug_power_x2", "power_factor": 2.0},
        {"variant": "cars_jun_jul", "start": "2015-06-01", "end": "2015-07-31"},
        {"variant": "leave_16", "leave_hour": 16.0},
        {"variant": "leave_18", "leave_hour": 18.0},
        {"variant": "rotate_2", "rotation": 2},
        {"variant": "rotate_4", "rotation": 4},
        {"variant": "rotate_6", "rotation": 6},
        {"variant": "clouds_seed1", "clouds": True},
    ]
    sens_tasks = []
    for variant in variants:
        for stay in STAYS:
            for rule in VALID_RULES:
                task = {
                    "city": "atlanta",
                    "stay": stay,
                    "rule": rule,
                    "kwp": 100.0,
                }
                task.update(variant)
                sens_tasks.append(task)
    sens_raw = _pool_map(sens_tasks, _run_task, processes=processes)
    sensitivity = []
    for result in sens_raw:
        sensitivity.append(
            {
                "variant": result["variant"],
                "stay": result["stay"],
                "rule": result["rule"],
                "share": _round_share(result["share"]),
                "peak_kw": _round_kw(result["peak_kw"]),
                "p95_kw": _round_kw(result["p95_kw"]),
            }
        )
    sensitivity.sort(
        key=lambda r: (
            [v["variant"] for v in variants].index(r["variant"]),
            STAYS.index(r["stay"]),
            VALID_RULES.index(r["rule"]),
        )
    )

    check_ok = True
    check_details = []
    for variant in variants:
        name = variant["variant"]
        vals = {
            r["rule"]: r["peak_kw"]
            for r in sens_raw
            if r["variant"] == name and r["stay"] == "until5"
        }
        ok = vals["wait"] > vals["now"] and vals["steady"] < vals["now"]
        check_ok = check_ok and ok
        check_details.append(
            {
                "variant": name,
                "ok": bool(ok),
                "until5_peaks_kw": {k: _round_kw(v) for k, v in vals.items()},
            }
        )
    if verbose:
        print(f"sensitivity peak check: wait > now > steady for until5 in every case: {check_ok}")

    solar_sums = {
        city: round(solar_yearly_kwh(city), 1) for city in CITY_ORDER
    }

    def max_concurrent(stay_kind: str) -> int:
        best = 0
        for day in atlanta_days:
            stay = day.recorded if stay_kind == "recorded" else day.until5
            events = []
            for a, b in zip(stay.arrival, stay.departure):
                events.append((float(a), 1))
                events.append((float(b), -1))
            events.sort()
            current = 0
            for _, delta in events:
                current += delta
                best = max(best, current)
        return int(best)

    session_energies = [float(v) for d in atlanta_days for v in d.recorded.energy_kwh]
    result = {
        "meta": {
            "version": "0.1.0",
            "car_energy_kwh": round(float(car_energy_year), 0),
            "days_selected": len(atlanta_days),
            "sessions_selected": len(session_energies),
            "mean_cars_per_day": round(
                float(np.mean([len(d.recorded) for d in atlanta_days])), 1
            ),
            "max_cars_per_day": int(max(len(d.recorded) for d in atlanta_days)),
            "mean_kwh_per_session": round(float(np.mean(session_energies)), 1),
            "plugs_in_use_recorded": max_concurrent("recorded"),
            "plugs_in_use_until5": max_concurrent("until5"),
            "car_days": 261,
            "cities": list(CITY_ORDER),
        },
        "solar_yearly_kwh_per_kwp": solar_sums,
        "table": table,
        "best_possible": best_possible,
        "months_atlanta_until5": months,
        "cloudy_day_atlanta_until5": cloudy_profile,
        "sunny_day_atlanta_until5": sunny_profile,
        "sensitivity": sensitivity,
        "sensitivity_check": {
            "passed": bool(check_ok),
            "cases": check_details,
        },
    }
    # Round meta values safely for JSON and sort keys recursively.
    return _round_json(result)


def _round_json(value):
    if isinstance(value, dict):
        items = sorted(value.items(), key=lambda item: str(item[0]))
        return {str(k): _round_json(v) for k, v in items}
    if isinstance(value, list):
        return [_round_json(v) for v in value]
    if isinstance(value, tuple):
        return [_round_json(v) for v in value]
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.floating, float)):
        v = float(value)
        if not np.isfinite(v):
            raise ValueError("non-finite number in study result")
        if v == int(v):
            return int(v)
        return round(v, 4)
    if isinstance(value, (np.integer, int)):
        return int(value)
    return value
