import numpy as np
import pytest

import worksun as ws
from worksun.data import Stay
from worksun.rules import simulate_day


def two_car_stay():
    return Stay(
        arrival=np.array([8.0, 8.0]),
        departure=np.array([9.0, 8.5]),
        energy_kwh=np.array([1.0, 2.0]),
        power_kw=np.array([4.0, 4.0]),
    )


def two_car_solar():
    solar = np.zeros(112)
    solar[33] = 0.04  # 4 kW at 100 kWp for one slot = 1.0 kWh
    return solar


def test_hand_solved_two_car_day_each_rule():
    stay = two_car_stay()
    solar = two_car_solar()
    expected = {"now": (2.0, 8.0), "wait": (2.0, 4.0), "steady": (2.0, 5.0)}
    for rule, (grid_energy, peak) in expected.items():
        result = simulate_day(stay, solar, rule, kwp=100.0)
        assert result.grid_energy_kwh == pytest.approx(grid_energy, abs=1e-9)
        assert result.grid_power_kw.max() == pytest.approx(peak, abs=1e-9)
        assert result.solar_energy_kwh == pytest.approx(1.0, abs=1e-9)
        assert result.car_energy_kwh == pytest.approx(3.0)
        assert result.grid_energy_kwh + result.solar_energy_kwh == pytest.approx(3.0)


def test_wait_gives_the_sun_to_urgent_energy_first():
    # Two equal cars can each take 1 kWh per slot for two slots and need 1.5 kWh,
    # so each must take 0.5 kWh in the first slot. The 1 kWh of sun covers both.
    stay = Stay(
        np.array([8.0, 8.0]), np.array([8.5, 8.5]), np.array([1.5, 1.5]), np.array([4.0, 4.0])
    )
    solar = np.zeros(112)
    solar[32] = 4.0
    result = simulate_day(stay, solar, "wait", kwp=1.0)
    assert result.grid_power_kw[32] == pytest.approx(0.0)
    assert result.grid_power_kw[33] == pytest.approx(8.0)


def test_energy_balance_and_limits_on_real_day():
    day = ws.load_car_days()[0]
    solar = ws.solar_for_local_day("atlanta", day.date)
    stay = day.until5
    for rule in ("now", "wait", "steady"):
        result = simulate_day(stay, solar, rule, kwp=100.0, return_trace=True)
        trace = result.charged_kwh
        assert trace.shape == (len(stay), 112)
        assert np.allclose(trace.sum(axis=1), stay.energy_kwh, atol=1e-7)
        overlap = np.clip(
            np.minimum(stay.departure[:, None], (np.arange(112) + 1)[None, :] * 0.25)
            - np.maximum(stay.arrival[:, None], np.arange(112)[None, :] * 0.25),
            0.0,
            0.25,
        )
        assert np.all(trace >= -1e-12)
        assert np.all(trace <= stay.power_kw[:, None] * overlap + 1e-8)
        assert np.all(trace[:, :1] >= 0)
        # No charging outside the stay.
        assert np.all(trace[overlap == 0.0] <= 1e-10)
        assert result.grid_energy_kwh + result.solar_energy_kwh == pytest.approx(
            stay.energy_kwh.sum(), abs=1e-7
        )
        assert result.grid_power_kw.min() >= -1e-12


def test_solar_year_has_expected_shape_and_sums():
    assert len(ws.build_solar("phoenix")) == 365 * 96
    yearly = {city: ws.solar_yearly_kwh(city) for city in ("phoenix", "atlanta", "detroit")}
    assert yearly["phoenix"] == pytest.approx(1692.0, abs=1.0)
    assert yearly["atlanta"] == pytest.approx(1294.0, abs=1.0)
    assert yearly["detroit"] == pytest.approx(1333.0, abs=1.0)


def test_known_reference_cases():
    cases = [
        ("phoenix", "recorded", "now", 0.828, 41.3, 31.6),
        ("phoenix", "until5", "wait", 0.984, 63.9, 6.6),
        ("atlanta", "recorded", "wait", 0.775, 45.1, 34.5),
        ("detroit", "recorded", "steady", 0.750, 34.3, 28.9),
    ]
    for city, stay, rule, share, peak, p95 in cases:
        out = ws.run_year(city, stay, rule, 100.0)
        assert out["share"] == pytest.approx(share, abs=0.002)
        assert out["peak_kw"] == pytest.approx(peak, abs=0.1)
        assert out["p95_kw"] == pytest.approx(p95, abs=0.1)


def test_lp_bounds_never_beaten():
    pytest.importorskip("scipy.optimize")
    from worksun.optimize import day_min_energy, day_min_energy_with_peak, day_min_peak

    stay = two_car_stay()
    solar = two_car_solar()
    lp_peak = day_min_peak(stay, solar, 100.0)
    lp_energy = day_min_energy(stay, solar, 100.0)
    lp_energy_limit = day_min_energy_with_peak(stay, solar, lp_peak, 100.0)
    assert lp_energy_limit >= lp_energy - 1e-7
    for rule in ("now", "wait", "steady"):
        res = simulate_day(stay, solar, rule, kwp=100.0)
        assert lp_peak <= res.grid_power_kw.max() + 1e-6
        assert lp_energy <= res.grid_energy_kwh + 1e-6
    # On a real day the optimum also beats every causal rule.
    day = ws.load_car_days()[0]
    solar_day = ws.solar_for_local_day("atlanta", day.date)
    peak_lp = day_min_peak(day.until5, solar_day, 100.0)
    energy_lp = day_min_energy(day.until5, solar_day, 100.0)
    for rule in ("now", "wait", "steady"):
        res = simulate_day(day.until5, solar_day, rule, kwp=100.0)
        assert peak_lp <= res.grid_power_kw.max() + 1e-6
        assert energy_lp <= res.grid_energy_kwh + 1e-6


def test_clear_errors():
    stay = two_car_stay()
    solar = two_car_solar()
    with pytest.raises(ValueError, match="unknown rule"):
        simulate_day(stay, solar, "bad", 100.0)
    with pytest.raises(ValueError, match="kwp"):
        simulate_day(stay, solar, "now", -1.0)
    with pytest.raises(ValueError, match="solar array"):
        simulate_day(stay, np.zeros(3), "now", 100.0)
    with pytest.raises(ValueError, match="departure after arrival"):
        Stay(np.array([9.0]), np.array([8.0]), np.array([1.0]), np.array([3.3]))
    with pytest.raises(ValueError, match="positive"):
        Stay(np.array([8.0]), np.array([9.0]), np.array([0.0]), np.array([3.3]))
    with pytest.raises(ValueError, match="unknown city"):
        ws.build_solar("seattle")
    with pytest.raises(ValueError, match="unknown city"):
        ws.load_weather("seattle")
    with pytest.raises(ValueError, match="unknown stay"):
        ws.run_year("atlanta", "forever", "now", 100.0)
    with pytest.raises(ValueError, match="unknown rule"):
        ws.run_year("atlanta", "until5", "bad", 100.0)
    with pytest.raises(ValueError, match="end_date"):
        ws.load_car_days("2015-10-02", "2015-07-27")
    with pytest.raises(ValueError, match="tilt_degrees"):
        ws.build_solar("atlanta", -1.0)
    with pytest.raises(ValueError, match="2015"):
        ws.solar_for_local_day("atlanta", "2016-01-01")
