"""Workplace solar charging: a compact model of workplace electric-car charging.

Public API:
    load_car_days, load_weather, build_solar, simulate_day, run_year,
    best_possible_year, run_study
"""

from .data import CarDay, Stay, load_car_days, load_weather
from .rules import DayResult, simulate_day
from .solar import build_solar, solar_for_local_day, solar_yearly_kwh
from .study import run_study, run_year

__version__ = "0.1.0"

__all__ = [
    "CarDay",
    "Stay",
    "DayResult",
    "load_car_days",
    "load_weather",
    "build_solar",
    "solar_for_local_day",
    "solar_yearly_kwh",
    "simulate_day",
    "run_year",
    "run_study",
    "__version__",
]
