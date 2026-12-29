import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import worksun as ws
from worksun.data import DATA_DIR

ROOT = Path(__file__).resolve().parents[1]


def test_data_shape_and_no_identifiers():
    car_file = DATA_DIR / "car_days.npz"
    weather_file = DATA_DIR / "weather.npz"
    assert car_file.exists() and weather_file.exists()
    assert car_file.stat().st_size + weather_file.stat().st_size < 1_000_000
    forbidden = ("user", "station", "site", "session", "location", "zip")
    with np.load(car_file) as car:
        keys = set(car.files)
        for key in keys:
            assert not any(word in key.lower() for word in forbidden), key
        assert len(car["arrival"]) == 3322
        for key in keys:
            assert car[key].dtype != object
            assert np.all(np.isfinite(car[key]))
        assert set(keys) >= {
            "date_ordinal",
            "arrival",
            "departure",
            "energy_kwh",
            "power_kw",
            "driver_group",
        }
    with np.load(weather_file) as weather:
        for key in weather.files:
            assert not any(word in key.lower() for word in forbidden), key
            assert weather[key].dtype != object
        assert weather["temperature_c"].shape == (3, 8760)
        assert weather["shortwave_wm2"].shape == (3, 8760)
        assert list(weather["cities"]) == ["phoenix", "atlanta", "detroit"]


def test_data_counts_and_plug_concurrency():
    days = ws.load_car_days()
    assert len(days) == 49
    counts = [len(day.recorded) for day in days]
    assert np.mean(counts) == pytest.approx(32.3, abs=0.05)
    assert max(counts) == 45
    assert sum(counts) == 1583

    def max_overlap(day, kind):
        stay = day.recorded if kind == "recorded" else day.until5
        events = []
        for a, b in zip(stay.arrival, stay.departure):
            events.append((a, 1))
            events.append((b, -1))
        events.sort()
        cur = best = 0
        for _, delta in events:
            cur += delta
            best = max(best, cur)
        return best

    assert max(max_overlap(d, "recorded") for d in days) == 19
    assert max(max_overlap(d, "until5") for d in days) == 34


def test_readme_numbers_equal_study_json():
    data = json.loads((ROOT / "results" / "study.json").read_text(encoding="utf-8"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert len(readme.splitlines()) <= 150
    table = data["table"]

    def lookup(city, stay, rule):
        return next(
            r
            for r in table
            if r["city"] == city and r["stay"] == stay and r["rule"] == rule and r["kwp"] == 100
        )

    expected_rows = {
        "| `now`: full power on arrival | as recorded": lookup("atlanta", "recorded", "now"),
        "| `wait`: wait for the sun | until 5 pm": lookup("atlanta", "until5", "wait"),
        "| `steady`: steady power plus spare sun | until 5 pm": lookup(
            "atlanta", "until5", "steady"
        ),
    }
    for label, row in expected_rows.items():
        expected = f"{label} | {100 * row['share']:.1f} % | {row['peak_kw']:.1f} kW |"
        assert expected in readme, expected
    for city in ("phoenix", "atlanta", "detroit"):
        now, wait, steady = (
            lookup(city, "recorded", "now"),
            lookup(city, "until5", "wait"),
            lookup(city, "until5", "steady"),
        )
        expected = (
            f"- {city.title()}: solar share {now['share']:.3f} recorded `now`, "
            f"{wait['share']:.3f} until-5 `wait`, {steady['share']:.3f} `steady`; "
            f"peaks {now['peak_kw']:.1f}, {wait['peak_kw']:.1f} and {steady['peak_kw']:.1f} kW."
        )
        assert expected in readme, expected
    best = next(
        r
        for r in data["best_possible"]
        if r["city"] == "atlanta" and r["stay"] == "until5"
    )
    expected = (
        "| best possible with a perfect forecast | until 5 pm | "
        f"{100 * best['share']:.1f} % | {best['min_peak_kw']:.1f} kW |"
    )
    assert expected in readme
    assert data["sensitivity_check"]["passed"] is True
    assert data["meta"]["plugs_in_use_recorded"] == 19
    assert data["meta"]["plugs_in_use_until5"] == 34


def test_quickstart_runs():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Quickstart", 1)[1].split("## How it was checked", 1)[0]
    code = re.search(r"```python\n(.*?)\n```", section, flags=re.S).group(1)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    env.setdefault("OPENBLAS_NUM_THREADS", "1")
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "now 0.6 51.5" in completed.stdout
    assert "wait 0.889 101.1" in completed.stdout
    assert "steady 0.85 33.5" in completed.stdout


def test_study_is_deterministic_and_sensitivity_check_present():
    data_path = ROOT / "results" / "study.json"
    first = json.loads(data_path.read_text(encoding="utf-8"))
    second = json.loads(json.dumps(first, sort_keys=True))
    assert first == second
    assert first["sensitivity_check"]["passed"] is True
    assert len(first["table"]) == 3 * 2 * 3 * 5
    assert len(first["months_atlanta_until5"]) == 12
    assert first["meta"]["car_energy_kwh"] == 49746
    assert first["cloudy_day_atlanta_until5"]["date"] == "2015-10-01"
    plug2 = next(
        r
        for r in first["sensitivity"]
        if r["variant"] == "plug_power_x2" and r["stay"] == "until5" and r["rule"] == "wait"
    )
    assert plug2["peak_kw"] == pytest.approx(179.0, abs=0.1)
