"""Best possible charging with perfect foresight of one day.

The daily problem is a linear programme solved with SciPy HiGHS.  Variables
are the energy each car receives in each slot and the grid energy in each
slot.  The three variants are:

(a) smallest grid peak,
(b) smallest grid energy,
(c) smallest grid energy with the yearly smallest peak as a limit.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix

from .data import CITIES, SLOT_HOURS, Stay, local_offset_hours
from .rules import N_SLOTS, T0, T1
from .solar import solar_year


def _pair_data(stay: Stay) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    present = np.clip(
        np.minimum(stay.departure[:, None], T1[None, :])
        - np.maximum(stay.arrival[:, None], T0[None, :]),
        0.0,
        SLOT_HOURS,
    )
    cap = stay.power_kw[:, None] * present
    pairs = np.argwhere(cap > 1e-12)
    cars = pairs[:, 0]
    slots = pairs[:, 1]
    values = cap[cars, slots]
    return cars, slots, values, cap


def _solve_day_lp(
    stay: Stay,
    solar_kwp_slots: np.ndarray,
    kwp: float,
    mode: str,
    peak_limit_kw: float | None = None,
) -> tuple[float, float]:
    """Return (objective, grid_energy_kwh) for one day LP."""
    n = len(stay)
    if n == 0:
        return 0.0, 0.0
    cars, slot_of_pair, cap_values, _ = _pair_data(stay)
    nx = len(cars)
    slots_used = np.unique(slot_of_pair)
    nu = len(slots_used)
    slot_index = {int(t): j for j, t in enumerate(slots_used)}
    slot_local = np.array([slot_index[int(t)] for t in slot_of_pair], dtype=np.int64)
    solar_e = (
        np.asarray(solar_kwp_slots, dtype=np.float64)[slots_used]
        * float(kwp)
        * SLOT_HOURS
    )

    if mode == "peak":
        nv = nx + nu + 1
        p_index = nx + nu
        c = np.zeros(nv, dtype=np.float64)
        c[p_index] = 1.0
    elif mode in ("energy", "energy_limit"):
        nv = nx + nu
        p_index = None
        c = np.zeros(nv, dtype=np.float64)
        c[nx:] = 1.0
    else:
        raise ValueError("mode must be 'peak', 'energy' or 'energy_limit'")

    # Equality constraints: every car receives exactly its required energy.
    eq_rows = cars
    eq_cols = np.arange(nx, dtype=np.int64)
    eq_data = np.ones(nx, dtype=np.float64)
    A_eq = coo_matrix((eq_data, (eq_rows, eq_cols)), shape=(n, nv)).tocsc()
    b_eq = stay.energy_kwh.copy()

    # Inequality constraints: sum_i x_it - g_t <= solar_t.
    rows = [slot_local]
    cols = [np.arange(nx, dtype=np.int64)]
    data = [np.ones(nx, dtype=np.float64)]
    rows.append(np.arange(nu, dtype=np.int64))
    cols.append(nx + np.arange(nu, dtype=np.int64))
    data.append(-np.ones(nu, dtype=np.float64))
    if mode == "peak":
        peak_row = nu + np.arange(nu, dtype=np.int64)
        rows.append(peak_row)
        cols.append(nx + np.arange(nu, dtype=np.int64))
        data.append(np.ones(nu, dtype=np.float64))
        rows.append(peak_row)
        cols.append(np.full(nu, p_index, dtype=np.int64))
        data.append(np.full(nu, -SLOT_HOURS, dtype=np.float64))
        nrows = 2 * nu
    else:
        nrows = nu
    A_ub = coo_matrix(
        (np.concatenate(data), (np.concatenate(rows), np.concatenate(cols))),
        shape=(nrows, nv),
    ).tocsc()
    b_ub = np.zeros(nrows, dtype=np.float64)
    b_ub[:nu] = solar_e

    bounds = [(0.0, float(cap_values[j])) for j in range(nx)]
    if mode == "peak":
        bounds.extend([(0.0, None)] * nu)
        bounds.append((0.0, None))
    else:
        if mode == "energy_limit" and peak_limit_kw is not None:
            g_upper = float(peak_limit_kw) * SLOT_HOURS
        else:
            g_upper = None
        bounds.extend([(0.0, g_upper)] * nu)

    result = linprog(
        c,
        A_ub=A_ub,
        b_ub=b_ub,
        A_eq=A_eq,
        b_eq=b_eq,
        bounds=bounds,
        method="highs",
    )
    if not result.success:
        raise RuntimeError(f"linear programme failed: {result.message}")
    if mode == "peak":
        peak = float(result.x[p_index])
        grid_energy = float(result.x[nx : nx + nu].sum())
        return peak, grid_energy
    grid_energy = float(result.x[nx : nx + nu].sum())
    return grid_energy, grid_energy


def day_min_peak(stay: Stay, solar_kwp_slots: np.ndarray, kwp: float = 100.0) -> float:
    """Smallest possible daily grid peak in kW."""
    peak, _ = _solve_day_lp(stay, solar_kwp_slots, kwp, "peak")
    return peak


def day_min_energy(stay: Stay, solar_kwp_slots: np.ndarray, kwp: float = 100.0) -> float:
    """Smallest possible daily grid energy in kWh."""
    energy, _ = _solve_day_lp(stay, solar_kwp_slots, kwp, "energy")
    return energy


def day_min_energy_with_peak(
    stay: Stay, solar_kwp_slots: np.ndarray, peak_limit_kw: float, kwp: float = 100.0
) -> float:
    """Smallest daily grid energy in kWh with a grid-peak limit in kW."""
    energy, _ = _solve_day_lp(stay, solar_kwp_slots, kwp, "energy_limit", peak_limit_kw)
    return energy


def best_possible_year(
    city: str,
    days: list,
    stay_kind: str,
    kwp: float = 100.0,
    tilt_degrees: float = 7.0,
) -> dict:
    """Yearly perfect-foresight optimum for a city and stay type."""
    if stay_kind not in ("recorded", "until5"):
        raise ValueError("stay_kind must be 'recorded' or 'until5'")
    key = str(city).strip().lower()
    if key not in CITIES:
        raise ValueError(f"unknown city {city!r}; choose from {list(CITIES)}")
    solar = solar_year(key, tilt_degrees)
    pools: dict[int, list] = {}
    for day in days:
        pools.setdefault(day.weekday, []).append(day)

    cases = []
    for doy in range(365):
        date = dt.date(2015, 1, 1) + dt.timedelta(days=doy)
        if date.weekday() >= 5:
            continue
        pool = pools.get(date.weekday(), [])
        if not pool:
            raise ValueError("no car days available for one of the weekdays")
        day = pool[(doy // 7) % len(pool)]
        stay = day.recorded if stay_kind == "recorded" else day.until5
        offset = local_offset_hours(key, date)
        base = doy * 96 + int(round(-offset * 4.0))
        indices = base + np.arange(N_SLOTS)
        local = np.zeros(N_SLOTS, dtype=np.float64)
        ok = (indices >= 0) & (indices < len(solar))
        local[ok] = solar[indices[ok]]
        cases.append((stay, local))

    day_min_peaks = [day_min_peak(stay, local, kwp) for stay, local in cases]
    year_peak = max(day_min_peaks)
    grid_total = 0.0
    car_total = 0.0
    for stay, local in cases:
        grid_total += day_min_energy_with_peak(stay, local, year_peak, kwp)
        car_total += float(stay.energy_kwh.sum())
    return {
        "min_peak_kw": float(year_peak),
        "grid_energy_kwh": float(grid_total),
        "car_energy_kwh": float(car_total),
        "share": float(1.0 - grid_total / car_total),
    }
