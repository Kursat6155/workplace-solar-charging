import assert from 'node:assert/strict';
import { readFileSync, statSync } from 'node:fs';
import { test } from 'node:test';

import {
  bestPeakMap,
  createGame,
  evaluateYear,
  findDayForDate,
  gameDayFromData,
  gameOutcome,
  localSolarForDoy,
  makeStay,
  parseCarDays,
  parseSolarBuffer,
  simulateDay,
  stepGame,
  yearPlan,
} from '../web/js/model.mjs';

const fixture = JSON.parse(
  readFileSync(new URL('./fixture.json', import.meta.url), 'utf8'),
);
const rawCarDays = readFileSync(new URL('../web/data/carDays.json', import.meta.url), 'utf8');
const carDays = parseCarDays(rawCarDays);
const bestJson = JSON.parse(
  readFileSync(new URL('../web/data/best.json', import.meta.url), 'utf8'),
);
const plan = yearPlan(carDays);

const solarByCity = {};
for (const city of ['phoenix', 'atlanta', 'detroit']) {
  const buffer = readFileSync(new URL(`../web/data/solar_${city}.bin`, import.meta.url));
  solarByCity[city] = parseSolarBuffer(buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength));
}

function relative(a, b) {
  return Math.abs(a - b) / Math.max(Math.abs(b), 1e-9);
}

test('year results match Python for three cities, both stays and three rules', () => {
  assert.equal(fixture.year.length, 18);
  for (const expected of fixture.year) {
    const result = evaluateYear({
      carDays,
      solarYear: solarByCity[expected.city],
      city: expected.city,
      stay: expected.stay,
      rule: expected.rule,
      kwp: expected.kwp,
      plan,
    });
    const label = `${expected.city} ${expected.stay} ${expected.rule}`;
    assert.ok(relative(result.share, expected.share) < 1e-3, `${label}: share differs`);
    assert.ok(relative(result.peakKw, expected.peak_kw) < 1e-3, `${label}: peak differs`);
    assert.ok(
      relative(result.gridEnergyKwh, expected.grid_energy_kwh) < 1e-3,
      `${label}: grid energy differs`,
    );
    assert.ok(
      relative(result.solarEnergyKwh, expected.solar_energy_kwh) < 1e-3,
      `${label}: solar energy differs`,
    );
    assert.ok(
      relative(result.carEnergyKwh, expected.car_energy_kwh) < 1e-3,
      `${label}: car energy differs`,
    );
  }
});

test('one day profile per rule matches Python within 0.05 kW', () => {
  const profile = fixture.profile;
  const item = findDayForDate(carDays, profile.date);
  const day = carDays.days[item.dayIndex];
  const local = localSolarForDoy(solarByCity[profile.city], profile.city, item.doy);
  for (let t = 0; t < 96; t += 1) {
    const sunKw = local[t] * profile.kwp;
    assert.ok(Math.abs(sunKw - profile.sun_kw[t]) < 0.05, `sun at slot ${t}`);
  }
  for (const rule of ['now', 'wait', 'steady']) {
    const result = simulateDay(day[profile.stay], local, rule, profile.kwp);
    let worst = 0;
    for (let t = 0; t < 96; t += 1) {
      worst = Math.max(worst, Math.abs(result.gridPowerKw[t] - profile.grid_kw[rule][t]));
    }
    assert.ok(worst < 0.05, `${rule}: grid profile differs by ${worst.toFixed(4)} kW`);
  }
});

test('stepGame with zero grid on a dark day leaves the whole energy missing', () => {
  const stay = makeStay([6.0, 7.0], [8.0, 9.0], [5.0, 2.0], [3.0, 2.0]);
  const state = createGame({ stay, solarKw: new Array(56).fill(0) });
  while (!state.done) stepGame(state, 0);
  const outcome = gameOutcome(state);
  assert.equal(outcome.shortCount, 2);
  assert.ok(Math.abs(outcome.missingKwh - 7.0) < 1e-9);
  assert.ok(Math.abs(outcome.shortEnergyKwh - 7.0) < 1e-9);
  assert.ok(Math.abs(outcome.gridEnergyKwh) < 1e-12);
  assert.ok(Math.abs(outcome.solarEnergyKwh) < 1e-12);
  assert.ok(Math.abs(outcome.deliveredKwh) < 1e-12);
});

test('stepGame keeps energy balance, plug limits and grid cap', () => {
  const gameDay = gameDayFromData({
    carDays,
    solarYear: solarByCity.atlanta,
    date: '2015-10-01',
  });
  const gridKw = 20;
  const state = createGame({ stay: gameDay.stay, solarKw: gameDay.solarWindow });
  const initial = state.initialEnergyKwh;
  let previousMissing = initial;
  let checkedSteps = 0;
  while (!state.done) {
    const before = Float64Array.from(state.remaining);
    const slot = state.slot;
    const info = stepGame(state, gridKw);
    let stepDelivered = 0;
    for (let i = 0; i < state.stay.arrival.length; i += 1) {
      const delta = before[i] - state.remaining[i];
      assert.ok(delta >= -1e-12, 'a car gained energy');
      const t0 = (state.startSlot + slot) * 0.25;
      const t1 = t0 + 0.25;
      const overlap = Math.max(
        0,
        Math.min(0.25, Math.min(state.stay.departure[i], t1) - Math.max(state.stay.arrival[i], t0)),
      );
      const cap = state.stay.powerKw[i] * overlap;
      assert.ok(delta <= cap + 1e-9, `car ${i} took more than its plug power`);
      stepDelivered += delta;
    }
    const stepEnergy = (info.gridPowerKw + info.sunUsedKw) * 0.25;
    assert.ok(Math.abs(stepEnergy - stepDelivered) < 1e-9, 'step energy balance');
    assert.ok(info.gridPowerKw <= gridKw + 1e-9, 'grid power above chosen cap');
    assert.ok(state.history.carsPluggedIn[slot] >= 0);
    assert.ok(info.energyMissingKwh <= previousMissing + 1e-9);
    previousMissing = info.energyMissingKwh;
    checkedSteps += 1;
  }
  assert.ok(checkedSteps === 56);
  const outcome = gameOutcome(state);
  assert.ok(outcome.allFull);
  assert.ok(Math.abs(outcome.gridEnergyKwh + outcome.solarEnergyKwh - initial) < 1e-6);
  assert.ok(Math.abs(outcome.gridEnergyKwh + outcome.solarEnergyKwh - outcome.deliveredKwh) < 1e-6);
  assert.ok(outcome.peakKw <= gridKw + 1e-9);
  assert.ok(outcome.peakKw > 0);
  assert.equal(outcome.missingKwh < 1e-5, true);
});

test('constant best-possible peak cannot beat the perfect forecast', () => {
  const date = '2015-10-01';
  const bestPeak = fixture.game.best_peak_kw[date];
  const bestMap = bestPeakMap(bestJson);
  assert.ok(Math.abs(bestMap.get(date) - bestPeak) < 1e-3);
  for (const [fixedDate, value] of Object.entries(fixture.game.best_peak_kw)) {
    assert.ok(Math.abs(bestMap.get(fixedDate) - value) < 1e-3, fixedDate);
  }
  const gameDay = gameDayFromData({
    carDays,
    solarYear: solarByCity.atlanta,
    date,
  });
  const state = createGame({ stay: gameDay.stay, solarKw: gameDay.solarWindow });
  while (!state.done) stepGame(state, bestPeak);
  const outcome = gameOutcome(state);
  assert.ok(outcome.peakKw <= bestPeak + 1e-6, 'used more than the constant peak');
  assert.ok(
    !(outcome.allFull && outcome.peakKw < bestPeak - 1e-3),
    'a full car park beat the perfect-foresight peak',
  );

  const below = createGame({ stay: gameDay.stay, solarKw: gameDay.solarWindow });
  while (!below.done) stepGame(below, bestPeak * 0.98);
  const belowOutcome = gameOutcome(below);
  assert.equal(belowOutcome.allFull, false, 'below the optimum everyone was full');
  assert.ok(belowOutcome.peakKw < bestPeak - 1e-3);
});

test('best.json covers all 261 weekdays and fixed days are listed', () => {
  assert.equal(bestJson.days.length, 261);
  assert.deepEqual(
    bestJson.days.map((entry) => entry.date),
    plan.map((entry) => entry.date),
  );
  for (const entry of bestJson.days) {
    assert.ok(Number.isFinite(entry.min_peak_kw));
    assert.ok(entry.min_peak_kw >= 0);
  }
  for (const value of Object.values(bestJson.fixed_days)) {
    assert.ok(plan.some((entry) => entry.date === value));
  }
});

test('browser data files are compact and anonymous', () => {
  for (const city of ['phoenix', 'atlanta', 'detroit']) {
    const path = new URL(`../web/data/solar_${city}.bin`, import.meta.url);
    const size = statSync(path).size;
    assert.ok(size < 700 * 1024, `${city} solar file is too large`);
    assert.equal(size, 365 * 96 * 2);
  }
  const carPath = new URL('../web/data/carDays.json', import.meta.url);
  assert.ok(statSync(carPath).size < 700 * 1024);
  const bestPath = new URL('../web/data/best.json', import.meta.url);
  assert.ok(statSync(bestPath).size < 700 * 1024);
  const parsed = JSON.parse(rawCarDays);
  assert.equal(parsed.days.length, 49);
  for (const day of parsed.days) {
    assert.deepEqual(Object.keys(day).sort(), ['date', 'recorded', 'until5', 'weekday']);
    for (const key of ['recorded', 'until5']) {
      for (const car of day[key]) {
        assert.equal(car.length, 4);
        for (const value of car) {
          assert.ok(Number.isFinite(value));
          assert.ok(Math.abs(value * 1000 - Math.round(value * 1000)) < 1e-6);
        }
      }
    }
  }
  for (const word of ['driver', 'site', 'user', 'station', 'session', 'location']) {
    assert.equal(rawCarDays.toLowerCase().includes(word), false, word);
  }
});

test('one year evaluation stays below 300 ms', () => {
  const item = { city: 'atlanta', stay: 'until5', rule: 'steady', kwp: 100 };
  evaluateYear({ carDays, solarYear: solarByCity.atlanta, ...item, plan });
  const start = performance.now();
  evaluateYear({ carDays, solarYear: solarByCity.atlanta, ...item, plan });
  const elapsed = performance.now() - start;
  assert.ok(elapsed < 300, `year took ${elapsed.toFixed(1)} ms`);
});
