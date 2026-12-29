// Pure charging model for the workplace solar car park page.
// No DOM access here: Node tests and the browser use the same code.

export const SLOT_HOURS = 0.25;
export const SLOTS_PER_DAY = 96;
export const N_SLOTS = 112;
export const YEAR_SLOTS = 365 * SLOTS_PER_DAY;
export const DEFAULT_KWP = 100;
export const VALID_RULES = ['now', 'wait', 'steady'];
export const CITIES = ['phoenix', 'atlanta', 'detroit'];
export const GAME_START_HOUR = 5;
export const GAME_END_HOUR = 19;
export const GAME_START_SLOT = 20;
export const GAME_SLOTS = 56;
export const GAME_KWP = 100;

export function makeStay(arrival, departure, energyKwh, powerKw) {
  return {
    arrival: Float64Array.from(arrival),
    departure: Float64Array.from(departure),
    energyKwh: Float64Array.from(energyKwh),
    powerKw: Float64Array.from(powerKw),
  };
}

function normalizeStay(stay) {
  if (stay && stay.arrival && stay.departure && stay.energyKwh && stay.powerKw) {
    return stay;
  }
  if (stay && stay.arrival && stay.departure && stay.energy_kwh && stay.power_kw) {
    return {
      arrival: stay.arrival,
      departure: stay.departure,
      energyKwh: stay.energy_kwh,
      powerKw: stay.power_kw,
    };
  }
  throw new Error('stay needs arrival, departure, energyKwh and powerKw');
}

export function parseCarDays(json) {
  const source = typeof json === 'string' ? JSON.parse(json) : json;
  const days = source.days.map((item) => {
    const make = (cars) =>
      makeStay(
        cars.map((car) => car[0]),
        cars.map((car) => car[1]),
        cars.map((car) => car[2]),
        cars.map((car) => car[3]),
      );
    return {
      date: item.date,
      weekday: item.weekday,
      recorded: make(item.recorded),
      until5: make(item.until5),
    };
  });
  return { days };
}

export function parseSolarBuffer(buffer) {
  const view = new DataView(buffer);
  const count = Math.floor(buffer.byteLength / 2);
  const out = new Float64Array(count);
  for (let i = 0; i < count; i += 1) {
    out[i] = view.getUint16(i * 2, true) / 10000;
  }
  return out;
}

export function localOffsetHours(city, doy) {
  const key = String(city).toLowerCase();
  if (!CITIES.includes(key)) throw new Error(`unknown city ${city}`);
  if (key === 'phoenix') return -7;
  return doy >= 66 && doy <= 303 ? -4 : -5;
}

export function localSolarForDoy(solarYear, city, doy) {
  const offset = localOffsetHours(city, doy);
  const base = doy * SLOTS_PER_DAY + Math.round(-offset * 4);
  const out = new Float64Array(N_SLOTS);
  for (let t = 0; t < N_SLOTS; t += 1) {
    const index = base + t;
    if (index >= 0 && index < solarYear.length) out[t] = solarYear[index];
  }
  return out;
}

function isoDate(doy) {
  const date = new Date(Date.UTC(2015, 0, 1 + doy));
  const month = String(date.getUTCMonth() + 1).padStart(2, '0');
  const day = String(date.getUTCDate()).padStart(2, '0');
  return `${date.getUTCFullYear()}-${month}-${day}`;
}

export function yearPlan(carDays) {
  const pools = [[], [], [], [], []];
  carDays.days.forEach((day, index) => {
    if (day.weekday >= 0 && day.weekday < 5) pools[day.weekday].push(index);
  });
  const plan = [];
  for (let doy = 0; doy < 365; doy += 1) {
    const jsDay = new Date(Date.UTC(2015, 0, 1 + doy)).getUTCDay();
    const weekday = (jsDay + 6) % 7;
    if (weekday >= 5) continue;
    const pool = pools[weekday];
    if (!pool || pool.length === 0) throw new Error(`no car days for weekday ${weekday}`);
    const index = pool[Math.floor(doy / 7) % pool.length];
    plan.push({ date: isoDate(doy), doy, weekday, dayIndex: index });
  }
  return plan;
}

export function overlapHours(stay, slot) {
  const t0 = slot * SLOT_HOURS;
  const t1 = t0 + SLOT_HOURS;
  const n = stay.arrival.length;
  const out = new Float64Array(n);
  for (let i = 0; i < n; i += 1) {
    const overlap = Math.min(stay.departure[i], t1) - Math.max(stay.arrival[i], t0);
    out[i] = Math.max(0, Math.min(SLOT_HOURS, overlap));
  }
  return out;
}

export function slotCapacities(stay) {
  const n = stay.arrival.length;
  const cap = new Float64Array(n * N_SLOTS);
  for (let t = 0; t < N_SLOTS; t += 1) {
    const t0 = t * SLOT_HOURS;
    const t1 = t0 + SLOT_HOURS;
    for (let i = 0; i < n; i += 1) {
      const overlap = Math.min(stay.departure[i], t1) - Math.max(stay.arrival[i], t0);
      const clipped = Math.max(0, Math.min(SLOT_HOURS, overlap));
      cap[i * N_SLOTS + t] = stay.powerKw[i] * clipped;
    }
  }
  return { carCount: n, slotCount: N_SLOTS, cap };
}

function sortBySlack(order, slack) {
  order.sort((a, b) => {
    if (slack[a] < slack[b]) return -1;
    if (slack[a] > slack[b]) return 1;
    return a - b;
  });
}

export function simulateDay(stayInput, solarSlots, rule, kwp = DEFAULT_KWP) {
  if (!VALID_RULES.includes(rule)) {
    throw new Error(`unknown rule ${rule}`);
  }
  if (!Number.isFinite(kwp) || kwp < 0) throw new Error('kwp must be non-negative');
  const stay = normalizeStay(stayInput);
  const n = stay.arrival.length;
  const gridPowerKw = new Float64Array(N_SLOTS);
  const solarUsedPowerKw = new Float64Array(N_SLOTS);
  if (n === 0) {
    return {
      rule,
      gridEnergyKwh: 0,
      solarEnergyKwh: 0,
      gridPowerKw,
      solarUsedPowerKw,
      carEnergyKwh: 0,
    };
  }
  const present = new Float64Array(n);
  const cap = new Float64Array(n);
  const rem = Float64Array.from(stay.energyKwh);
  const charge = new Float64Array(n);
  const base = new Float64Array(n);
  const poss = new Float64Array(n);
  const slack = new Float64Array(n);
  const order = [];
  let gridEnergy = 0;
  let solarEnergy = 0;
  const carEnergy = stay.energyKwh.reduce((sum, value) => sum + value, 0);

  for (let t = 0; t < N_SLOTS; t += 1) {
    let allDone = true;
    for (let i = 0; i < n; i += 1) {
      if (rem[i] > 1e-12) {
        allDone = false;
        break;
      }
    }
    if (allDone) break;
    const t0 = t * SLOT_HOURS;
    const t1 = t0 + SLOT_HOURS;
    order.length = 0;
    for (let i = 0; i < n; i += 1) {
      const overlap = Math.min(stay.departure[i], t1) - Math.max(stay.arrival[i], t0);
      const clipped = Math.max(0, Math.min(SLOT_HOURS, overlap));
      present[i] = clipped;
      cap[i] = stay.powerKw[i] * clipped;
      charge[i] = 0;
      if (clipped > 0 && rem[i] > 1e-12) order.push(i);
    }
    if (order.length === 0) continue;
    const sunE = solarSlots[t] * kwp * SLOT_HOURS;
    let totalE = 0;
    let usedSolar = 0;

    if (rule === 'now') {
      for (const i of order) {
        charge[i] = Math.min(rem[i], cap[i]);
        totalE += charge[i];
      }
      usedSolar = Math.min(sunE, totalE);
    } else {
      for (const i of order) {
        const left = stay.departure[i] - Math.max(stay.arrival[i], t0);
        poss[i] = Math.max(0, left) * stay.powerKw[i];
        slack[i] = (poss[i] - rem[i]) / stay.powerKw[i];
      }
      sortBySlack(order, slack);
      if (rule === 'steady') {
        let baseTotal = 0;
        for (const i of order) {
          base[i] = rem[i] * (cap[i] / Math.max(poss[i], 1e-12));
          baseTotal += base[i];
        }
        let spare = Math.max(0, sunE - baseTotal);
        for (const i of order) charge[i] = base[i];
        if (spare > 1e-12) {
          for (const i of order) {
            if (spare <= 1e-12) break;
            const room = Math.min(rem[i] - base[i], cap[i] - base[i]);
            if (room <= 0) continue;
            const amount = Math.min(room, spare);
            charge[i] += amount;
            spare -= amount;
          }
        }
      } else {
        let mustTotal = 0;
        for (const i of order) {
          const future = Math.max(0, stay.departure[i] - t1) * stay.powerKw[i];
          const must = Math.max(0, Math.min(rem[i] - future, Math.min(rem[i], cap[i])));
          charge[i] = must;
          mustTotal += must;
        }
        let spare = Math.max(0, sunE - mustTotal);
        if (spare > 1e-12) {
          for (const i of order) {
            if (spare <= 1e-12) break;
            const room = Math.min(rem[i], cap[i]) - charge[i];
            if (room <= 0) continue;
            const amount = Math.min(room, spare);
            charge[i] += amount;
            spare -= amount;
          }
        }
      }
      for (const i of order) totalE += charge[i];
      usedSolar = Math.min(sunE, totalE);
    }

    const gridE = totalE - usedSolar;
    for (const i of order) {
      rem[i] -= charge[i];
      if (Math.abs(rem[i]) < 1e-9) rem[i] = 0;
    }
    gridPowerKw[t] = gridE / SLOT_HOURS;
    solarUsedPowerKw[t] = usedSolar / SLOT_HOURS;
    gridEnergy += gridE;
    solarEnergy += usedSolar;
  }

  let maxRem = 0;
  for (let i = 0; i < n; i += 1) maxRem = Math.max(maxRem, rem[i]);
  if (maxRem > 1e-5) {
    throw new Error(`rule ${rule} left ${maxRem.toFixed(6)} kWh uncharged`);
  }
  return {
    rule,
    gridEnergyKwh: gridEnergy,
    solarEnergyKwh: solarEnergy,
    gridPowerKw,
    solarUsedPowerKw,
    carEnergyKwh: carEnergy,
  };
}

export function evaluateYear({
  carDays,
  solarYear,
  city,
  stay = 'until5',
  rule = 'now',
  kwp = DEFAULT_KWP,
  plan = null,
}) {
  if (!VALID_RULES.includes(rule)) throw new Error(`unknown rule ${rule}`);
  if (stay !== 'recorded' && stay !== 'until5') throw new Error(`unknown stay ${stay}`);
  if (!Number.isFinite(kwp) || kwp < 0) throw new Error('kwp must be non-negative');
  const yearPlanItems = plan || yearPlan(carDays);
  let gridEnergy = 0;
  let solarEnergy = 0;
  let carEnergy = 0;
  let yearPeak = 0;
  const days = [];
  for (const item of yearPlanItems) {
    const local = localSolarForDoy(solarYear, city, item.doy);
    const stayDay = carDays.days[item.dayIndex][stay];
    const result = simulateDay(stayDay, local, rule, kwp);
    gridEnergy += result.gridEnergyKwh;
    solarEnergy += result.solarEnergyKwh;
    carEnergy += result.carEnergyKwh;
    let dayPeak = 0;
    for (let t = 0; t < N_SLOTS; t += 1) {
      if (result.gridPowerKw[t] > dayPeak) dayPeak = result.gridPowerKw[t];
    }
    if (dayPeak > yearPeak) yearPeak = dayPeak;
    let sunAvailable = 0;
    for (let t = GAME_START_SLOT; t < GAME_START_SLOT + GAME_SLOTS; t += 1) {
      sunAvailable += local[t] * kwp * SLOT_HOURS;
    }
    days.push({
      date: item.date,
      doy: item.doy,
      dayIndex: item.dayIndex,
      gridEnergyKwh: result.gridEnergyKwh,
      solarEnergyKwh: result.solarEnergyKwh,
      carEnergyKwh: result.carEnergyKwh,
      peakKw: dayPeak,
      sunAvailableKwh: sunAvailable,
    });
  }
  return {
    city,
    stay,
    rule,
    kwp,
    share: carEnergy > 0 ? 1 - gridEnergy / carEnergy : 0,
    peakKw: yearPeak,
    gridEnergyKwh: gridEnergy,
    solarEnergyKwh: solarEnergy,
    carEnergyKwh: carEnergy,
    days,
  };
}

export function maxConcurrent(days, stayKind) {
  let best = 0;
  for (const day of days) {
    const stay = day[stayKind];
    const events = [];
    for (let i = 0; i < stay.arrival.length; i += 1) {
      events.push([stay.arrival[i], 1]);
      events.push([stay.departure[i], -1]);
    }
    events.sort((a, b) => {
      if (a[0] !== b[0]) return a[0] - b[0];
      return a[1] - b[1];
    });
    let current = 0;
    for (const event of events) {
      current += event[1];
      if (current > best) best = current;
    }
  }
  return best;
}

export function findDayForDate(carDays, date) {
  const plan = yearPlan(carDays);
  const item = plan.find((entry) => entry.date === date);
  if (!item) throw new Error(`no weekday ${date} in 2015`);
  return item;
}

// Clip a stay to the 5:00 to 19:00 game window. Cars outside that window are
// left out; the plug power is raised where clipping would make the stay
// impossible so that a perfect forecast can still fill every car.
export function clipGameStay(stayInput) {
  const stay = normalizeStay(stayInput);
  const arr = [];
  const dep = [];
  const energy = [];
  const power = [];
  for (let i = 0; i < stay.arrival.length; i += 1) {
    const a = Math.max(stay.arrival[i], GAME_START_HOUR);
    const b = stay.departure[i];
    // A car that leaves after the game day is left out, not squeezed into it.
    if (b > GAME_END_HOUR || b - a <= 1e-6) continue;
    const e = stay.energyKwh[i];
    arr.push(a);
    dep.push(b);
    energy.push(e);
    power.push(Math.max(stay.powerKw[i], e / (b - a)));
  }
  return makeStay(arr, dep, energy, power);
}

export function createGame({ stay, solarKw, startSlot = GAME_START_SLOT, slots = GAME_SLOTS }) {
  const clipped = clipGameStay(stay);
  const n = clipped.arrival.length;
  const startHour = startSlot * SLOT_HOURS;
  const present = new Float64Array(n * slots);
  for (let j = 0; j < slots; j += 1) {
    const t0 = (startSlot + j) * SLOT_HOURS;
    const t1 = t0 + SLOT_HOURS;
    for (let i = 0; i < n; i += 1) {
      const overlap = Math.min(clipped.departure[i], t1) - Math.max(clipped.arrival[i], t0);
      present[i * slots + j] = Math.max(0, Math.min(SLOT_HOURS, overlap));
    }
  }
  const remaining = Float64Array.from(clipped.energyKwh);
  let total = 0;
  for (let i = 0; i < n; i += 1) total += clipped.energyKwh[i];
  return {
    stay: clipped,
    solarKw: Float64Array.from(solarKw),
    startSlot,
    startHour,
    slots,
    present,
    remaining,
    initialEnergyKwh: total,
    gridEnergyKwh: 0,
    solarEnergyKwh: 0,
    peakGridKw: 0,
    slot: 0,
    done: slots === 0,
    history: {
      sunUsedKw: new Float64Array(slots),
      gridUsedKw: new Float64Array(slots),
      sunAvailableKw: new Float64Array(slots),
      gridSetKw: new Float64Array(slots),
      energyMissingKwh: new Float64Array(slots),
      carsPluggedIn: new Float64Array(slots),
    },
    _slack: new Float64Array(n),
    _poss: new Float64Array(n),
    _charge: new Float64Array(n),
  };
}

function carsPluggedAt(state, time) {
  let count = 0;
  const stay = state.stay;
  for (let i = 0; i < stay.arrival.length; i += 1) {
    if (stay.arrival[i] <= time + 1e-9 && stay.departure[i] > time + 1e-9) count += 1;
  }
  return count;
}

function energyMissing(state) {
  let total = 0;
  for (let i = 0; i < state.remaining.length; i += 1) total += state.remaining[i];
  return total;
}

export function stepGame(state, gridPowerKw) {
  if (state.done) {
    return {
      slot: state.slot,
      time: state.startHour + state.slot * SLOT_HOURS,
      carsPluggedIn: 0,
      energyMissingKwh: energyMissing(state),
      gridPowerKw: 0,
      solarPowerKw: 0,
      sunUsedKw: 0,
      peakGridKw: state.peakGridKw,
      done: true,
    };
  }
  const j = state.slot;
  const n = state.stay.arrival.length;
  const t0 = (state.startSlot + j) * SLOT_HOURS;
  const t1 = t0 + SLOT_HOURS;
  const stay = state.stay;
  const order = [];
  for (let i = 0; i < n; i += 1) {
    const overlap = state.present[i * state.slots + j];
    if (overlap > 0 && state.remaining[i] > 1e-12) {
      order.push(i);
      const left = stay.departure[i] - Math.max(stay.arrival[i], t0);
      state._poss[i] = Math.max(0, left) * stay.powerKw[i];
      state._slack[i] = (state._poss[i] - state.remaining[i]) / stay.powerKw[i];
    }
  }
  order.sort((a, b) => {
    if (state._slack[a] < state._slack[b]) return -1;
    if (state._slack[a] > state._slack[b]) return 1;
    return a - b;
  });
  const gridSet = Math.max(0, Number.isFinite(gridPowerKw) ? gridPowerKw : 0);
  const sunKw = state.solarKw[j];
  let supply = (sunKw + gridSet) * SLOT_HOURS;
  let totalCharge = 0;
  for (let k = 0; k < n; k += 1) state._charge[k] = 0;
  for (const i of order) {
    if (supply <= 1e-12) break;
    const cap = stay.powerKw[i] * state.present[i * state.slots + j];
    const room = Math.min(state.remaining[i], cap);
    if (room <= 0) continue;
    const amount = Math.min(room, supply);
    state._charge[i] = amount;
    supply -= amount;
    totalCharge += amount;
  }
  const sunE = sunKw * SLOT_HOURS;
  const sunUsedE = Math.min(sunE, totalCharge);
  const gridUsedE = totalCharge - sunUsedE;
  const gridUsedKw = gridUsedE / SLOT_HOURS;
  const sunUsedKw = sunUsedE / SLOT_HOURS;
  for (const i of order) {
    state.remaining[i] -= state._charge[i];
    if (Math.abs(state.remaining[i]) < 1e-9) state.remaining[i] = 0;
  }
  state.gridEnergyKwh += gridUsedE;
  state.solarEnergyKwh += sunUsedE;
  if (gridUsedKw > state.peakGridKw) state.peakGridKw = gridUsedKw;
  const time = state.startHour + (j + 1) * SLOT_HOURS;
  const missing = energyMissing(state);
  const pluggedAtEnd = carsPluggedAt(state, time);
  state.history.sunUsedKw[j] = sunUsedKw;
  state.history.gridUsedKw[j] = gridUsedKw;
  state.history.sunAvailableKw[j] = sunKw;
  state.history.gridSetKw[j] = gridSet;
  state.history.energyMissingKwh[j] = missing;
  state.history.carsPluggedIn[j] = pluggedAtEnd;
  state.slot += 1;
  state.done = state.slot >= state.slots;
  return {
    slot: state.slot,
    time,
    carsPluggedIn: pluggedAtEnd,
    energyMissingKwh: missing,
    gridPowerKw: gridUsedKw,
    solarPowerKw: sunKw,
    sunUsedKw,
    peakGridKw: state.peakGridKw,
    done: state.done,
  };
}

export function gameOutcome(state) {
  const short = [];
  let shortEnergy = 0;
  for (let i = 0; i < state.remaining.length; i += 1) {
    if (state.remaining[i] > 1e-5) {
      short.push({ index: i, missingKwh: state.remaining[i] });
      shortEnergy += state.remaining[i];
    }
  }
  return {
    done: state.done,
    peakKw: state.peakGridKw,
    gridEnergyKwh: state.gridEnergyKwh,
    solarEnergyKwh: state.solarEnergyKwh,
    deliveredKwh: state.initialEnergyKwh - energyMissing(state),
    missingKwh: energyMissing(state),
    shortCount: short.length,
    shortEnergyKwh: shortEnergy,
    short,
    allFull: short.length === 0,
  };
}

export function gameDayFromData({ carDays, solarYear, date, city = 'atlanta', kwp = GAME_KWP }) {
  const item = findDayForDate(carDays, date);
  const day = carDays.days[item.dayIndex];
  const local = localSolarForDoy(solarYear, city, item.doy);
  const solarWindow = new Float64Array(GAME_SLOTS);
  for (let j = 0; j < GAME_SLOTS; j += 1) {
    solarWindow[j] = local[GAME_START_SLOT + j] * kwp;
  }
  return {
    date,
    dayIndex: item.dayIndex,
    stay: clipGameStay(day.until5),
    solarPerKwp: local,
    solarWindow,
  };
}

export function bestPeakMap(bestJson) {
  const map = new Map();
  for (const entry of bestJson.days) map.set(entry.date, entry.min_peak_kw);
  return map;
}
