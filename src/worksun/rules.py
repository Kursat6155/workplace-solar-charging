"""Charging rules on 15-minute local slots.

Three causal rules are provided:

``now``
    Charge at full plug power from arrival until full.
``wait``
    Charge what a car could not receive later any more; spare sun goes to the
    car with the least slack first. The grid only covers what the sun cannot.
``steady``
    Each car takes a steady fraction of its missing energy; spare sun is
    added on top, least-slack car first.

A car may use its plug power times the part of a slot in which it is present.
Every car receives its recorded energy by departure.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .data import SLOT_HOURS, Stay

VALID_RULES = ("now", "wait", "steady")
N_SLOTS = 112
SLOTS = np.arange(N_SLOTS, dtype=np.float64)
T0 = SLOTS * SLOT_HOURS
T1 = T0 + SLOT_HOURS


@dataclass
class DayResult:
    rule: str
    grid_energy_kwh: float
    solar_energy_kwh: float
    grid_power_kw: np.ndarray
    car_energy_kwh: float
    charged_kwh: np.ndarray | None = None


def _overlap_hours(stay: Stay) -> np.ndarray:
    """Presence hours of each car in each 15-minute slot, shape (cars, slots)."""
    if len(stay) == 0:
        return np.zeros((0, N_SLOTS), dtype=np.float64)
    arr = stay.arrival[:, None]
    dep = stay.departure[:, None]
    overlap = np.minimum(dep, T1[None, :]) - np.maximum(arr, T0[None, :])
    return np.clip(overlap, 0.0, SLOT_HOURS)


def simulate_day(
    stay: Stay,
    solar_kwp_slots: np.ndarray,
    rule: str,
    kwp: float = 100.0,
    return_trace: bool = False,
) -> DayResult:
    """Simulate one car day with a causal rule.

    Parameters
    ----------
    stay:
        Cars' arrival, departure, required energy and plug power.
    solar_kwp_slots:
        Solar output in kW per kWp for the local slots (length at least 112).
    rule:
        One of ``"now"``, ``"wait"`` or ``"steady"``.
    kwp:
        Canopy size in kWp.
    return_trace:
        Also return a ``(cars, 112)`` array of delivered energy in kWh.
    """
    if rule not in VALID_RULES:
        raise ValueError(f"unknown rule {rule!r}; choose from {list(VALID_RULES)}")
    if not np.isfinite(kwp) or kwp < 0:
        raise ValueError("kwp must be a non-negative number")
    solar = np.asarray(solar_kwp_slots, dtype=np.float64)
    if solar.ndim != 1 or len(solar) < N_SLOTS:
        raise ValueError(f"solar array must have at least {N_SLOTS} slots")
    if np.any(solar < -1e-12):
        raise ValueError("solar slots must be non-negative")

    n = len(stay)
    if n == 0:
        empty_trace = np.zeros((0, N_SLOTS)) if return_trace else None
        return DayResult(rule, 0.0, 0.0, np.zeros(N_SLOTS), 0.0, empty_trace)

    present = _overlap_hours(stay)
    cap = stay.power_kw[:, None] * present
    rem = stay.energy_kwh.copy()
    grid_energy = 0.0
    solar_energy = 0.0
    grid_power = np.zeros(N_SLOTS, dtype=np.float64)
    trace = np.zeros((n, N_SLOTS), dtype=np.float64) if return_trace else None

    for t in range(N_SLOTS):
        if np.all(rem <= 1e-12):
            break
        present_t = present[:, t]
        cap_t = cap[:, t]
        active = (present_t > 0.0) & (rem > 1e-12)
        if not np.any(active):
            continue
        idxs = np.where(active)[0]
        t0 = T0[t]
        t1 = T1[t]
        sun_e = float(solar[t]) * kwp * SLOT_HOURS
        charge = np.zeros(n, dtype=np.float64)

        if rule == "now":
            charge[idxs] = np.minimum(rem[idxs], cap_t[idxs])
            total_e = float(charge[idxs].sum())
            used_solar = min(sun_e, total_e)
            grid_e_t = total_e - used_solar
        elif rule == "steady":
            poss = np.clip(stay.departure - np.maximum(stay.arrival, t0), 0.0, None) * stay.power_kw
            base = np.zeros(n, dtype=np.float64)
            base[idxs] = rem[idxs] * (cap_t[idxs] / np.maximum(poss[idxs], 1e-12))
            spare = max(0.0, sun_e - float(base[idxs].sum()))
            extra = np.zeros(n, dtype=np.float64)
            if spare > 1e-12:
                slack = (poss - rem) / stay.power_kw
                order = idxs[np.argsort(slack[idxs], kind="stable")]
                for i in order:
                    if spare <= 1e-12:
                        break
                    room = min(rem[i] - base[i], cap_t[i] - base[i])
                    if room <= 0.0:
                        continue
                    amount = min(room, spare)
                    extra[i] = amount
                    spare -= amount
            charge[idxs] = base[idxs] + extra[idxs]
            total_e = float(charge[idxs].sum())
            used_solar = min(sun_e, total_e)
            grid_e_t = total_e - used_solar
        else:  # wait
            poss = np.clip(stay.departure - np.maximum(stay.arrival, t0), 0.0, None) * stay.power_kw
            slack = (poss - rem) / stay.power_kw
            order = idxs[np.argsort(slack[idxs], kind="stable")]
            # Energy a car could no longer receive after this slot must flow now.
            future = np.clip(stay.departure - t1, 0.0, None) * stay.power_kw
            must = np.clip(rem - future, 0.0, np.minimum(rem, cap_t))
            charge[idxs] = must[idxs]
            spare = max(0.0, sun_e - float(must[idxs].sum()))
            for i in order:
                if spare <= 1e-12:
                    break
                room = min(rem[i], cap_t[i]) - charge[i]
                if room <= 0.0:
                    continue
                amount = min(room, spare)
                charge[i] += amount
                spare -= amount
            total_e = float(charge[idxs].sum())
            used_solar = min(sun_e, total_e)
            grid_e_t = total_e - used_solar

        if return_trace:
            trace[:, t] = charge
        rem = rem - charge
        rem[np.abs(rem) < 1e-9] = 0.0
        grid_power[t] = grid_e_t / SLOT_HOURS
        grid_energy += grid_e_t
        solar_energy += used_solar

    if np.any(rem > 1e-5):
        raise RuntimeError(f"rule {rule!r} left {float(rem.max()):.6f} kWh uncharged")
    return DayResult(
        rule=rule,
        grid_energy_kwh=float(grid_energy),
        solar_energy_kwh=float(solar_energy),
        grid_power_kw=grid_power,
        car_energy_kwh=float(stay.energy_kwh.sum()),
        charged_kwh=trace,
    )
