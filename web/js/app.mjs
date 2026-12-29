// Page interaction, charts and the two browser views.
// Model equations live in model.mjs; this file handles the page and data files.

import {
  GAME_KWP,
  GAME_SLOTS,
  GAME_START_SLOT,
  VALID_RULES,
  bestPeakMap,
  createGame,
  evaluateYear,
  gameDayFromData,
  gameOutcome,
  localSolarForDoy,
  maxConcurrent,
  parseCarDays,
  parseSolarBuffer,
  simulateDay,
  stepGame,
  yearPlan,
} from './model.mjs';

const SVG_NS = 'http://www.w3.org/2000/svg';
const RULE_LABELS = {
  now: 'Charge on arrival',
  wait: 'Wait for the sun',
  steady: 'Steady plus sun',
};
const RULE_COLORS = {
  now: 'var(--rule-now)',
  wait: 'var(--rule-wait)',
  steady: 'var(--rule-steady)',
};

const els = {
  body: document.body,
  dataError: document.getElementById('data-error'),
  dataErrorText: document.getElementById('data-error-text'),
  dataRetry: document.getElementById('data-retry'),
  viewGame: document.getElementById('view-game'),
  viewYear: document.getElementById('view-year'),
  gameView: document.getElementById('game-view'),
  yearView: document.getElementById('year-view'),
  liveStatus: document.getElementById('live-status'),
  statTime: document.getElementById('stat-time'),
  statCars: document.getElementById('stat-cars'),
  statMissing: document.getElementById('stat-missing'),
  statPeak: document.getElementById('stat-peak'),
  dayFieldset: document.getElementById('day-fieldset'),
  gridPower: document.getElementById('grid-power'),
  gridPowerValue: document.getElementById('grid-power-value'),
  gameStart: document.getElementById('game-start'),
  gamePause: document.getElementById('game-pause'),
  gameRestart: document.getElementById('game-restart'),
  stepSlot: document.getElementById('step-slot'),
  speedGroup: document.getElementById('speed-group'),
  speedButtons: [...document.querySelectorAll('.speed-btn')],
  lot: document.getElementById('lot'),
  gameChart: document.getElementById('game-chart'),
  gameResult: document.getElementById('game-result'),
  ruleNowPeak: document.getElementById('rule-now-peak'),
  ruleWaitPeak: document.getElementById('rule-wait-peak'),
  ruleSteadyPeak: document.getElementById('rule-steady-peak'),
  gameBestPeak: document.getElementById('game-best-peak'),
  cityFieldset: document.getElementById('city-fieldset'),
  yearKwp: document.getElementById('year-kwp'),
  yearKwpValue: document.getElementById('year-kwp-value'),
  ruleFieldset: document.getElementById('rule-fieldset'),
  stayFieldset: document.getElementById('stay-fieldset'),
  yearStatus: document.getElementById('year-status'),
  statYearShare: document.getElementById('stat-year-share'),
  statYearPeak: document.getElementById('stat-year-peak'),
  statYearGrid: document.getElementById('stat-year-grid'),
  statYearPlugs: document.getElementById('stat-year-plugs'),
  daySunniest: document.getElementById('day-sunniest'),
  dayWorst: document.getElementById('day-worst'),
  yearDayDate: document.getElementById('year-day-date'),
  yearDayChart: document.getElementById('year-day-chart'),
  yearDayDesc: document.getElementById('year-day-desc'),
  yearRulesChart: document.getElementById('year-rules-chart'),
  yearRulesDesc: document.getElementById('year-rules-desc'),
  yearExplain: document.getElementById('year-explain'),
};

const state = {
  view: 'game',
  data: {
    carDays: null,
    best: null,
    bestMap: null,
    plan: null,
    solar: {},
  },
  game: {
    dayChoice: 'mixed',
    date: null,
    ctx: null,
    state: null,
    tiles: [],
    running: false,
    finished: false,
    gridPower: 30,
    speed: 1,
    accumulator: 0,
    lastTs: null,
    rafId: 0,
    reduced: false,
    lastSurprise: null,
  },
  year: {
    city: 'atlanta',
    kwp: 100,
    rule: 'steady',
    stay: 'until5',
    selectedDay: 'worst',
    results: null,
    token: 0,
    timer: 0,
    cache: new Map(),
  },
};

let corePromise = null;
const solarPromises = {};

function checkedValue(name) {
  const input = document.querySelector(`input[name="${name}"]:checked`);
  return input ? input.value : null;
}

function formatClock(hours) {
  const totalMinutes = Math.round(hours * 60);
  const h = Math.floor(totalMinutes / 60);
  const m = totalMinutes % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}

function formatEnergy(value) {
  return Math.abs(value) < 0.05 ? '0.0' : value.toFixed(1);
}

function formatShortEnergy(value) {
  return value < 0.1 ? value.toFixed(2) : value.toFixed(1);
}

function formatPeak(value) {
  return value.toFixed(1);
}

function capitalize(text) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

// ---------------------------------------------------------------------------
// Data loading with Retry
// ---------------------------------------------------------------------------

async function fetchJson(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${response.status} for ${url}`);
  return response.json();
}

async function ensureCore() {
  if (state.data.carDays && state.data.best) return;
  if (!corePromise) {
    corePromise = (async () => {
      const [carJson, bestJson] = await Promise.all([
        fetchJson('data/carDays.json'),
        fetchJson('data/best.json'),
      ]);
      state.data.carDays = parseCarDays(carJson);
      state.data.best = bestJson;
      state.data.bestMap = bestPeakMap(bestJson);
      state.data.plan = yearPlan(state.data.carDays);
    })();
    try {
      await corePromise;
    } finally {
      corePromise = null;
    }
    return;
  }
  await corePromise;
}

async function ensureSolar(city) {
  if (state.data.solar[city]) return;
  if (!solarPromises[city]) {
    solarPromises[city] = (async () => {
      const response = await fetch(`data/solar_${city}.bin`);
      if (!response.ok) throw new Error(`${response.status} for solar_${city}.bin`);
      const buffer = await response.arrayBuffer();
      state.data.solar[city] = parseSolarBuffer(buffer);
    })();
    try {
      await solarPromises[city];
    } finally {
      delete solarPromises[city];
    }
    return;
  }
  await solarPromises[city];
}

function showDataError(show) {
  els.dataError.hidden = !show;
  if (show) {
    els.dataErrorText.textContent = 'Could not load the data files. Press Retry.';
  }
}

// ---------------------------------------------------------------------------
// Small SVG helpers
// ---------------------------------------------------------------------------

function svgEl(tag, attrs = {}, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  if (text !== undefined) node.textContent = text;
  return node;
}

function clearSvg(svg) {
  while (svg.firstChild) svg.removeChild(svg.firstChild);
}

function svgSize(svg, fallbackW, fallbackH) {
  const rect = svg.getBoundingClientRect();
  const w = Math.round(rect.width) > 40 ? Math.round(rect.width) : fallbackW;
  const h = Math.round(rect.height) > 40 ? Math.round(rect.height) : fallbackH;
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  return { w, h };
}

function niceMax(value) {
  if (!(value > 0)) return 10;
  const scaled = value * 1.08;
  const exp = Math.floor(Math.log10(scaled));
  const fraction = scaled / 10 ** exp;
  const steps = [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10];
  let chosen = 10;
  for (const step of steps) {
    if (fraction <= step + 1e-12) {
      chosen = step;
      break;
    }
  }
  return chosen * 10 ** exp;
}

function axisValue(value) {
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

// ---------------------------------------------------------------------------
// Game view
// ---------------------------------------------------------------------------

function dateForChoice(choice) {
  if (choice === 'surprise') {
    const plan = state.data.plan;
    let date = plan[Math.floor(Math.random() * plan.length)].date;
    let guard = 0;
    while (plan.length > 1 && date === state.game.lastSurprise && guard < 10) {
      date = plan[Math.floor(Math.random() * plan.length)].date;
      guard += 1;
    }
    state.game.lastSurprise = date;
    return date;
  }
  return state.data.best.fixed_days[choice];
}

function computeDayRuleStats(gameDay) {
  const stats = {};
  for (const rule of VALID_RULES) {
    const result = simulateDay(gameDay.stay, gameDay.solarPerKwp, rule, GAME_KWP);
    let peak = 0;
    for (let t = 0; t < result.gridPowerKw.length; t += 1) {
      if (result.gridPowerKw[t] > peak) peak = result.gridPowerKw[t];
    }
    stats[rule] = { peakKw: peak, gridEnergyKwh: result.gridEnergyKwh };
  }
  return stats;
}

function updateGameCompare() {
  const ctx = state.game.ctx;
  if (!ctx) return;
  els.ruleNowPeak.textContent = `${formatPeak(ctx.ruleStats.now.peakKw)} kW`;
  els.ruleWaitPeak.textContent = `${formatPeak(ctx.ruleStats.wait.peakKw)} kW`;
  els.ruleSteadyPeak.textContent = `${formatPeak(ctx.ruleStats.steady.peakKw)} kW`;
  els.gameBestPeak.textContent = `${formatPeak(ctx.bestPeak)} kW`;
}

function carsPluggedAtTime(stay, time) {
  let count = 0;
  for (let i = 0; i < stay.arrival.length; i += 1) {
    if (stay.arrival[i] <= time + 1e-9 && stay.departure[i] > time + 1e-9) count += 1;
  }
  return count;
}

function buildLot(ctx) {
  els.lot.textContent = '';
  const stay = ctx.stay;
  const order = [];
  for (let i = 0; i < stay.arrival.length; i += 1) order.push(i);
  order.sort((a, b) => stay.departure[a] - stay.departure[b] || a - b);
  state.game.tiles = order.map((index) => {
    const li = document.createElement('li');
    li.className = 'car-tile';
    const fill = document.createElement('span');
    fill.className = 'tile-fill';
    const timeEl = document.createElement('span');
    timeEl.className = 'tile-time';
    timeEl.textContent = formatClock(stay.departure[index]);
    const stateEl = document.createElement('span');
    stateEl.className = 'tile-state';
    stateEl.textContent = '0 %';
    li.append(fill, timeEl, stateEl);
    els.lot.append(li);
    return { index, li, fill, timeEl, stateEl };
  });
}

function loadGameDate(date, choice, announce) {
  stopGameLoop();
  const g = state.game;
  g.running = false;
  g.accumulator = 0;
  g.lastTs = null;
  const gameDay = gameDayFromData({
    carDays: state.data.carDays,
    solarYear: state.data.solar.atlanta,
    date,
    city: 'atlanta',
    kwp: GAME_KWP,
  });
  const ruleStats = computeDayRuleStats(gameDay);
  const bestPeak = state.data.bestMap.get(date);
  g.ctx = {
    date,
    choice,
    stay: gameDay.stay,
    solarPerKwp: gameDay.solarPerKwp,
    solarWindow: gameDay.solarWindow,
    bestPeak: bestPeak === undefined ? 0 : bestPeak,
    ruleStats,
  };
  g.date = date;
  g.finished = false;
  g.state = createGame({ stay: g.ctx.stay, solarKw: g.ctx.solarWindow });
  buildLot(g.ctx);
  updateGameCompare();
  updateButtons();
  updateGameReadings();
  updateLot();
  renderGameChart();
  els.gameResult.textContent =
    'Set the grid power and press Start. Compare your peak with the three rules and the best possible with a perfect forecast.';
  if (announce) els.liveStatus.textContent = 'New day loaded. Press Start.';
}

function resetGame(announce) {
  const g = state.game;
  if (!g.ctx) return;
  stopGameLoop();
  g.running = false;
  g.finished = false;
  g.accumulator = 0;
  g.lastTs = null;
  g.state = createGame({ stay: g.ctx.stay, solarKw: g.ctx.solarWindow });
  buildLot(g.ctx);
  updateButtons();
  updateGameReadings();
  updateLot();
  renderGameChart();
  els.gameResult.textContent =
    'Set the grid power and press Start. Compare your peak with the three rules and the best possible with a perfect forecast.';
  if (announce) els.liveStatus.textContent = 'Restarted.';
}

function updateButtons() {
  const g = state.game;
  const ready = Boolean(g.ctx && g.state);
  els.gameStart.disabled = !ready || g.running || g.finished;
  els.gamePause.disabled = !ready || !g.running;
  els.gameRestart.disabled = !ready;
  els.stepSlot.disabled = !ready || g.finished;
  els.gameStart.hidden = g.reduced;
  els.gamePause.hidden = g.reduced;
  els.speedGroup.hidden = g.reduced;
  els.stepSlot.hidden = !g.reduced;
  for (const button of els.speedButtons) {
    button.setAttribute(
      'aria-pressed',
      Number(button.dataset.speed) === g.speed ? 'true' : 'false',
    );
  }
}

function updateGameReadings() {
  const g = state.game;
  const st = g.state;
  if (!st) return;
  const time = st.startHour + st.slot * 0.25;
  let missing = 0;
  for (let i = 0; i < st.remaining.length; i += 1) missing += st.remaining[i];
  els.statTime.textContent = formatClock(time);
  els.statCars.textContent = String(carsPluggedAtTime(st.stay, time));
  els.statMissing.textContent = formatEnergy(missing);
  els.statPeak.textContent = formatPeak(st.peakGridKw);
}

function updateLot() {
  const g = state.game;
  const st = g.state;
  if (!st) return;
  const time = st.startHour + st.slot * 0.25;
  for (const tile of g.tiles) {
    const i = tile.index;
    const total = st.stay.energyKwh[i];
    const missing = st.remaining[i];
    const delivered = Math.max(0, total - missing);
    const fraction = total > 0 ? Math.max(0, Math.min(1, delivered / total)) : 1;
    tile.fill.style.height = `${(fraction * 100).toFixed(1)}%`;
    const departed = st.done || time >= st.stay.departure[i] - 1e-9;
    if (departed) {
      tile.li.classList.add('left');
      if (missing > 1e-5) {
        tile.li.classList.add('short');
        const text = `short ${formatShortEnergy(missing)} kWh`;
        tile.stateEl.textContent = text;
        tile.li.setAttribute(
          'aria-label',
          `Car leaving at ${tile.timeEl.textContent}: ${text}`,
        );
      } else {
        tile.li.classList.remove('short');
        tile.stateEl.textContent = 'full';
        tile.li.setAttribute(
          'aria-label',
          `Car leaving at ${tile.timeEl.textContent}: full`,
        );
      }
    } else {
      tile.li.classList.remove('left', 'short');
      const percent = Math.round(fraction * 100);
      tile.stateEl.textContent = `${percent} %`;
      tile.li.setAttribute(
        'aria-label',
        `Car leaving at ${tile.timeEl.textContent}: ${percent} % charged`,
      );
    }
  }
}

function renderGameChart() {
  const svg = els.gameChart;
  const { w, h } = svgSize(svg, 340, 210);
  clearSvg(svg);
  const left = 42;
  const right = 12;
  const top = 18;
  const bottom = 28;
  const plotW = Math.max(20, w - left - right);
  const plotH = Math.max(20, h - top - bottom);
  const yMax = 120;
  const xFor = (fraction) => left + plotW * Math.max(0, Math.min(1, fraction));
  const yFor = (value) => top + plotH * (1 - Math.max(0, Math.min(yMax, value)) / yMax);

  for (const value of [0, 30, 60, 90, 120]) {
    const y = yFor(value);
    if (value > 0) {
      svg.append(
        svgEl('line', { class: 'chart-grid', x1: left, x2: left + plotW, y1: y, y2: y }),
      );
    }
    svg.append(
      svgEl(
        'text',
        { class: 'chart-tick', x: left - 6, y: y + 4, 'text-anchor': 'end' },
        String(value),
      ),
    );
  }
  svg.append(svgEl('text', { class: 'chart-tick', x: 4, y: 12 }, 'kW'));
  svg.append(
    svgEl('line', {
      class: 'chart-axis',
      x1: left,
      x2: left,
      y1: top,
      y2: top + plotH,
    }),
  );
  svg.append(
    svgEl('line', {
      class: 'chart-axis',
      x1: left,
      x2: left + plotW,
      y1: top + plotH,
      y2: top + plotH,
    }),
  );
  const xTicks = w < 420 ? [5, 9, 13, 19] : [5, 9, 13, 17, 19];
  for (const hour of xTicks) {
    const fraction = (hour - 5) / 14;
    const x = xFor(fraction);
    svg.append(
      svgEl('line', {
        class: 'chart-axis',
        x1: x,
        x2: x,
        y1: top + plotH,
        y2: top + plotH + 4,
      }),
    );
    const anchor = hour === 5 ? 'start' : hour === 19 ? 'end' : 'middle';
    svg.append(
      svgEl(
        'text',
        { class: 'chart-tick', x, y: h - 8, 'text-anchor': anchor },
        `${String(hour).padStart(2, '0')}:00`,
      ),
    );
  }

  const st = state.game.state;
  if (!st || st.slot === 0) return;
  const sunPoints = [];
  const gridPoints = [];
  for (let j = 0; j < st.slot; j += 1) {
    const fraction = (j + 1) / GAME_SLOTS;
    const x = xFor(fraction);
    sunPoints.push([x, yFor(st.history.sunAvailableKw[j])]);
    gridPoints.push([x, yFor(st.history.gridUsedKw[j])]);
  }
  const path = (points) =>
    points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p[0].toFixed(2)} ${p[1].toFixed(2)}`).join(' ');
  if (sunPoints.length > 1) {
    svg.append(svgEl('path', { class: 'chart-line-sun', d: path(sunPoints) }));
    svg.append(svgEl('path', { class: 'chart-line-grid', d: path(gridPoints) }));
  }
  const last = sunPoints.length - 1;
  svg.append(
    svgEl('circle', {
      class: 'chart-line-sun',
      cx: sunPoints[last][0].toFixed(2),
      cy: sunPoints[last][1].toFixed(2),
      r: 3,
      style: 'fill: var(--sun)',
    }),
  );
  svg.append(
    svgEl('circle', {
      class: 'chart-line-grid',
      cx: gridPoints[last][0].toFixed(2),
      cy: gridPoints[last][1].toFixed(2),
      r: 3,
      style: 'fill: var(--grid)',
    }),
  );
  const currentX = xFor(st.slot / GAME_SLOTS);
  if (st.slot < GAME_SLOTS) {
    svg.append(
      svgEl('line', {
        class: 'chart-marker',
        x1: currentX,
        x2: currentX,
        y1: top,
        y2: top + plotH,
      }),
    );
  }
}

function advanceSlot(announceManual) {
  const g = state.game;
  if (!g.state || g.state.done) return;
  const info = stepGame(g.state, g.gridPower);
  updateGameReadings();
  updateLot();
  renderGameChart();
  if (g.state.done) {
    finishGame();
    return;
  }
  if (announceManual) {
    els.liveStatus.textContent =
      `Time ${formatClock(info.time)}, ${info.carsPluggedIn} cars plugged in, ` +
      `${formatEnergy(info.energyMissingKwh)} kWh still missing.`;
  }
}

function startGame() {
  const g = state.game;
  if (!g.ctx || !g.state || g.finished || g.running) return;
  g.running = true;
  g.lastTs = null;
  g.accumulator = 0;
  els.liveStatus.textContent = 'Running.';
  updateButtons();
  g.rafId = requestAnimationFrame(gameTick);
}

function pauseGame(announce) {
  const g = state.game;
  if (!g.running) return;
  g.running = false;
  if (g.rafId) cancelAnimationFrame(g.rafId);
  g.rafId = 0;
  g.lastTs = null;
  updateButtons();
  els.liveStatus.textContent = 'Paused.';
}

function stopGameLoop() {
  const g = state.game;
  g.running = false;
  if (g.rafId) cancelAnimationFrame(g.rafId);
  g.rafId = 0;
  g.lastTs = null;
}

function gameTick(ts) {
  const g = state.game;
  if (!g.running) return;
  if (g.lastTs === null) g.lastTs = ts;
  const dt = Math.min(0.25, Math.max(0, (ts - g.lastTs) / 1000));
  g.lastTs = ts;
  g.accumulator += dt * 2 * g.speed;
  let steps = 0;
  while (g.accumulator >= 1 && g.running && !g.state.done && steps < 24) {
    g.accumulator -= 1;
    steps += 1;
    advanceSlot(false);
  }
  if (g.running && !g.state.done) g.rafId = requestAnimationFrame(gameTick);
}

function finishGame() {
  const g = state.game;
  g.running = false;
  if (g.rafId) cancelAnimationFrame(g.rafId);
  g.rafId = 0;
  g.finished = true;
  updateButtons();
  updateGameReadings();
  updateLot();
  renderGameChart();
  const outcome = gameOutcome(g.state);
  const ctx = g.ctx;
  const peakText = formatPeak(outcome.peakKw);
  const gridText = formatEnergy(outcome.gridEnergyKwh);
  let text;
  if (outcome.allFull) {
    text = `Peak ${peakText} kW, grid energy ${gridText} kWh. Everyone got home full.`;
    if (outcome.peakKw <= ctx.bestPeak + 0.05) {
      text += ' You matched the best possible with a perfect forecast.';
    } else {
      text += ` The best possible with a perfect forecast is ${formatPeak(ctx.bestPeak)} kW.`;
    }
  } else {
    const carText =
      outcome.shortCount === 1 ? '1 car left short' : `${outcome.shortCount} cars left short`;
    text =
      `Peak ${peakText} kW, grid energy ${gridText} kWh. Not everyone got home full: ` +
      `${carText}, ${formatShortEnergy(outcome.shortEnergyKwh)} kWh missing. ` +
      `The best possible with a perfect forecast is ${formatPeak(ctx.bestPeak)} kW.`;
  }
  els.gameResult.textContent = text;
  els.liveStatus.textContent = 'Day finished.';
}

async function loadGameData(announce) {
  try {
    showDataError(false);
    await ensureCore();
    await ensureSolar('atlanta');
    const choice = checkedValue('day') || 'mixed';
    state.game.dayChoice = choice;
    const date = dateForChoice(choice);
    loadGameDate(date, choice, announce);
    return true;
  } catch (error) {
    showDataError(true);
    updateButtons();
    return false;
  }
}

function bindGameControls() {
  els.dayFieldset.addEventListener('change', (event) => {
    if (event.target.name !== 'day') return;
    const choice = event.target.value;
    state.game.dayChoice = choice;
    if (!state.data.carDays || !state.data.solar.atlanta) {
      loadGameData(true);
      return;
    }
    const date = dateForChoice(choice);
    loadGameDate(date, choice, true);
  });

  els.gridPower.addEventListener('input', () => {
    const value = Number(els.gridPower.value);
    state.game.gridPower = value;
    els.gridPowerValue.textContent = `${value} kW`;
  });

  els.gameStart.addEventListener('click', startGame);
  els.gamePause.addEventListener('click', () => pauseGame(true));
  els.gameRestart.addEventListener('click', () => resetGame(true));
  els.stepSlot.addEventListener('click', () => {
    if (state.game.running) pauseGame(false);
    advanceSlot(true);
  });

  for (const button of els.speedButtons) {
    button.addEventListener('click', () => {
      state.game.speed = Number(button.dataset.speed);
      updateButtons();
    });
  }
}

function reducedMotionQuery() {
  return window.matchMedia('(prefers-reduced-motion: reduce)');
}

function applyReducedMotion() {
  const query = reducedMotionQuery();
  const update = () => {
    const g = state.game;
    const was = g.reduced;
    g.reduced = Boolean(query.matches);
    if (g.reduced && g.running) pauseGame(false);
    updateButtons();
    if (!was && g.reduced) {
      els.liveStatus.textContent = 'Reduced motion: use Next 15 minutes.';
    }
  };
  update();
  if (query.addEventListener) query.addEventListener('change', update);
  else if (query.addListener) query.addListener(update);
}

// ---------------------------------------------------------------------------
// Year view
// ---------------------------------------------------------------------------

function cacheGet(key) {
  if (!state.year.cache.has(key)) return null;
  const value = state.year.cache.get(key);
  state.year.cache.delete(key);
  state.year.cache.set(key, value);
  return value;
}

function cacheSet(key, value) {
  state.year.cache.delete(key);
  state.year.cache.set(key, value);
  while (state.year.cache.size > 30) {
    const oldest = state.year.cache.keys().next().value;
    state.year.cache.delete(oldest);
  }
}

async function computeYear() {
  const y = state.year;
  const token = ++y.token;
  const { city, kwp, rule, stay } = y;
  try {
    showDataError(false);
    els.yearStatus.textContent = 'Loading data…';
    await ensureCore();
    if (token !== y.token) return;
    if (!state.data.solar[city]) {
      els.yearStatus.textContent = 'Loading weather data…';
      await ensureSolar(city);
    }
  } catch (error) {
    if (token !== y.token) return;
    els.yearStatus.textContent = '';
    showDataError(true);
    return;
  }
  if (token !== y.token) return;
  const results = {};
  let announcedCalculating = false;
  for (const ruleKey of VALID_RULES) {
    const key = `${city}|${stay}|${ruleKey}|${kwp}`;
    let result = cacheGet(key);
    if (!result) {
      if (!announcedCalculating) {
        els.yearStatus.textContent = 'Calculating the year…';
        announcedCalculating = true;
      }
      await new Promise((resolve) => setTimeout(resolve, 0));
      if (token !== y.token) return;
      result = evaluateYear({
        carDays: state.data.carDays,
        solarYear: state.data.solar[city],
        city,
        stay,
        rule: ruleKey,
        kwp,
        plan: state.data.plan,
      });
      cacheSet(key, result);
    }
    results[ruleKey] = result;
  }
  if (token !== y.token) return;
  y.results = results;
  els.yearStatus.textContent = 'Year result updated.';
  updateYearDisplay();
}

function scheduleYearCompute(delay) {
  state.year.token += 1;
  window.clearTimeout(state.year.timer);
  state.year.timer = window.setTimeout(() => computeYear(), delay);
}

function pickYearDay(days, mode) {
  let best = days[0];
  for (const day of days) {
    if (mode === 'sunniest') {
      if (day.sunAvailableKwh > best.sunAvailableKwh) best = day;
    } else if (day.peakKw > best.peakKw) {
      best = day;
    }
  }
  return best;
}

function updateDayButtons() {
  const sunniest = state.year.selectedDay === 'sunniest';
  els.daySunniest.setAttribute('aria-pressed', sunniest ? 'true' : 'false');
  els.dayWorst.setAttribute('aria-pressed', sunniest ? 'false' : 'true');
}

function buildExplain(results) {
  const y = state.year;
  const cityName = capitalize(y.city);
  const stayText = y.stay === 'until5' ? 'cars staying until 5 pm' : 'cars staying as recorded';
  const pct = (key) => `${(results[key].share * 100).toFixed(0)} %`;
  const kw = (key) => `${formatPeak(results[key].peakKw)} kW`;
  const head =
    `${cityName}, ${y.kwp} kWp solar roof, ${stayText}. ` +
    `${RULE_LABELS[y.rule]}: ${pct(y.rule)} of the energy comes from the sun and the ` +
    `highest grid power of the year is ${kw(y.rule)}.`;
  if (y.rule === 'now') {
    return `${head} The cars fill up early, often before the sun is strong.`;
  }
  const compare = `Charging on arrival gives ${pct('now')} and ${kw('now')}.`;
  if (y.rule === 'wait' && results.wait.peakKw > results.now.peakKw * 1.1) {
    return `${head} ${compare} On a cloudy day most cars are still waiting late in the afternoon and then need the grid together.`;
  }
  if (y.rule === 'steady' && results.steady.peakKw < results.now.peakKw * 0.95) {
    return `${head} ${compare} Every car gets a little power all the time, so no late rush builds up.`;
  }
  return `${head} ${compare}`;
}

function renderYearDayChart(dayRecord) {
  const y = state.year;
  const item = state.data.plan.find((entry) => entry.date === dayRecord.date);
  if (!item) return;
  const day = state.data.carDays.days[item.dayIndex];
  const local = localSolarForDoy(state.data.solar[y.city], y.city, item.doy);
  const result = simulateDay(day[y.stay], local, y.rule, y.kwp);
  const available = [];
  const sunUsed = [];
  const grid = [];
  for (let t = GAME_START_SLOT; t < GAME_START_SLOT + GAME_SLOTS; t += 1) {
    available.push(local[t] * y.kwp);
    sunUsed.push(result.solarUsedPowerKw[t]);
    grid.push(result.gridPowerKw[t]);
  }
  els.yearDayDate.textContent =
    `${dayRecord.date}, ${y.selectedDay === 'sunniest' ? 'sunniest day' : 'highest grid power'}`;
  els.yearDayDesc.textContent =
    `Stacked sun used and grid power from 5:00 to 19:00 on ${dayRecord.date}, ` +
    'with available sun as a dashed outline.';

  const svg = els.yearDayChart;
  const { w, h } = svgSize(svg, 340, 220);
  clearSvg(svg);
  const left = 44;
  const right = 12;
  const top = 24;
  const bottom = 28;
  const plotW = Math.max(20, w - left - right);
  const plotH = Math.max(20, h - top - bottom);
  let rawMax = 0;
  for (let i = 0; i < GAME_SLOTS; i += 1) {
    rawMax = Math.max(rawMax, available[i], sunUsed[i] + grid[i]);
  }
  const yMax = niceMax(rawMax);
  const xEdge = (i) => left + (plotW * i) / GAME_SLOTS;
  const yFor = (value) => top + plotH * (1 - Math.max(0, Math.min(yMax, value)) / yMax);

  for (let k = 0; k <= 4; k += 1) {
    const value = (yMax * k) / 4;
    const y = yFor(value);
    if (k > 0) {
      svg.append(
        svgEl('line', { class: 'chart-grid', x1: left, x2: left + plotW, y1: y, y2: y }),
      );
    }
    svg.append(
      svgEl(
        'text',
        { class: 'chart-tick', x: left - 6, y: y + 4, 'text-anchor': 'end' },
        axisValue(value),
      ),
    );
  }
  svg.append(svgEl('text', { class: 'chart-tick', x: 4, y: 12 }, 'kW'));
  svg.append(
    svgEl('text', { class: 'chart-label', x: left + plotW, y: 15, 'text-anchor': 'end' }, dayRecord.date),
  );
  svg.append(
    svgEl('line', { class: 'chart-axis', x1: left, x2: left, y1: top, y2: top + plotH }),
  );
  svg.append(
    svgEl('line', {
      class: 'chart-axis',
      x1: left,
      x2: left + plotW,
      y1: top + plotH,
      y2: top + plotH,
    }),
  );
  const xTicks = w < 420 ? [5, 9, 13, 19] : [5, 9, 13, 17, 19];
  for (const hour of xTicks) {
    const fraction = (hour - 5) / 14;
    const x = left + plotW * fraction;
    svg.append(
      svgEl('line', {
        class: 'chart-axis',
        x1: x,
        x2: x,
        y1: top + plotH,
        y2: top + plotH + 4,
      }),
    );
    const anchor = hour === 5 ? 'start' : hour === 19 ? 'end' : 'middle';
    svg.append(
      svgEl(
        'text',
        { class: 'chart-tick', x, y: h - 8, 'text-anchor': anchor },
        `${String(hour).padStart(2, '0')}:00`,
      ),
    );
  }

  const topValues = sunUsed.map((value, i) => value + grid[i]);
  let sunPath = `M ${xEdge(0).toFixed(2)} ${yFor(0).toFixed(2)}`;
  for (let i = 0; i < GAME_SLOTS; i += 1) {
    const y = yFor(sunUsed[i]).toFixed(2);
    sunPath += ` L ${xEdge(i).toFixed(2)} ${y} L ${xEdge(i + 1).toFixed(2)} ${y}`;
  }
  sunPath += ` L ${xEdge(GAME_SLOTS).toFixed(2)} ${yFor(0).toFixed(2)} Z`;
  svg.append(svgEl('path', { class: 'chart-area-sun', d: sunPath }));

  let gridPath = `M ${xEdge(0).toFixed(2)} ${yFor(topValues[0]).toFixed(2)}`;
  for (let i = 0; i < GAME_SLOTS; i += 1) {
    const y = yFor(topValues[i]).toFixed(2);
    gridPath += ` L ${xEdge(i).toFixed(2)} ${y} L ${xEdge(i + 1).toFixed(2)} ${y}`;
  }
  for (let i = GAME_SLOTS - 1; i >= 0; i -= 1) {
    const y = yFor(sunUsed[i]).toFixed(2);
    gridPath += ` L ${xEdge(i + 1).toFixed(2)} ${y} L ${xEdge(i).toFixed(2)} ${y}`;
  }
  gridPath += ' Z';
  svg.append(svgEl('path', { class: 'chart-area-grid', d: gridPath }));

  let availablePath = `M ${xEdge(0).toFixed(2)} ${yFor(available[0]).toFixed(2)}`;
  for (let i = 0; i < GAME_SLOTS; i += 1) {
    const y = yFor(available[i]).toFixed(2);
    availablePath += ` L ${xEdge(i).toFixed(2)} ${y} L ${xEdge(i + 1).toFixed(2)} ${y}`;
  }
  svg.append(svgEl('path', { class: 'chart-line-available', d: availablePath }));
}

function pointShape(rule, cx, cy, size, chosen) {
  const cls = `chart-point-${rule}${chosen ? ' chosen' : ''}`;
  if (rule === 'now') {
    return svgEl('circle', { class: cls, cx: cx.toFixed(2), cy: cy.toFixed(2), r: size });
  }
  if (rule === 'wait') {
    const s = size * 1.25;
    const d =
      `M ${cx.toFixed(2)} ${(cy - s).toFixed(2)} ` +
      `L ${(cx + s).toFixed(2)} ${cy.toFixed(2)} ` +
      `L ${cx.toFixed(2)} ${(cy + s).toFixed(2)} ` +
      `L ${(cx - s).toFixed(2)} ${cy.toFixed(2)} Z`;
    return svgEl('path', { class: cls, d });
  }
  const s = size;
  return svgEl('rect', {
    class: cls,
    x: (cx - s).toFixed(2),
    y: (cy - s).toFixed(2),
    width: (2 * s).toFixed(2),
    height: (2 * s).toFixed(2),
    rx: 1,
  });
}

function boxesOverlap(a, b) {
  return !(a.x2 < b.x1 || a.x1 > b.x2 || a.y2 < b.y1 || a.y1 > b.y2);
}

function renderRulesChart(results) {
  const y = state.year;
  const svg = els.yearRulesChart;
  const { w, h } = svgSize(svg, 340, 235);
  clearSvg(svg);
  const left = 46;
  const right = 16;
  const top = 30;
  const bottom = 34;
  const plotW = Math.max(20, w - left - right);
  const plotH = Math.max(20, h - top - bottom);
  const points = VALID_RULES.map((rule) => ({
    rule,
    peak: results[rule].peakKw,
    share: results[rule].share * 100,
    chosen: rule === y.rule,
  }));
  const xMax = niceMax(Math.max(10, ...points.map((point) => point.peak)));
  const yMax = 100;
  const xFor = (value) => left + plotW * Math.max(0, Math.min(1, value / xMax));
  const yFor = (value) => top + plotH * (1 - Math.max(0, Math.min(yMax, value)) / yMax);

  for (const value of [0, 25, 50, 75, 100]) {
    const py = yFor(value);
    if (value > 0) {
      svg.append(
        svgEl('line', { class: 'chart-grid', x1: left, x2: left + plotW, y1: py, y2: py }),
      );
    }
    svg.append(
      svgEl(
        'text',
        { class: 'chart-tick', x: left - 6, y: py + 4, 'text-anchor': 'end' },
        String(value),
      ),
    );
  }
  svg.append(svgEl('text', { class: 'chart-tick', x: 4, y: 13 }, 'Solar share (%)'));
  for (let k = 0; k <= 4; k += 1) {
    const value = (xMax * k) / 4;
    const px = left + (plotW * k) / 4;
    svg.append(
      svgEl('line', {
        class: 'chart-axis',
        x1: px,
        x2: px,
        y1: top + plotH,
        y2: top + plotH + 4,
      }),
    );
    const label = xMax >= 20 ? value.toFixed(0) : value.toFixed(1);
    const anchor = k === 0 ? 'start' : k === 4 ? 'end' : 'middle';
    svg.append(
      svgEl('text', { class: 'chart-tick', x: px, y: h - 18, 'text-anchor': anchor }, label),
    );
  }
  svg.append(
    svgEl(
      'text',
      { class: 'chart-tick', x: left + plotW / 2, y: h - 4, 'text-anchor': 'middle' },
      'Highest grid power (kW)',
    ),
  );
  svg.append(
    svgEl('line', { class: 'chart-axis', x1: left, x2: left, y1: top, y2: top + plotH }),
  );
  svg.append(
    svgEl('line', {
      class: 'chart-axis',
      x1: left,
      x2: left + plotW,
      y1: top + plotH,
      y2: top + plotH,
    }),
  );

  const drawn = points.map((point) => ({
    ...point,
    cx: xFor(point.peak),
    cy: yFor(point.share),
  }));

  for (const point of drawn) {
    if (point.chosen) {
      svg.append(
        svgEl('circle', {
          class: 'chart-point-chosen',
          cx: point.cx.toFixed(2),
          cy: point.cy.toFixed(2),
          r: 10,
          fill: 'none',
        }),
      );
    }
    svg.append(pointShape(point.rule, point.cx, point.cy, point.chosen ? 5.5 : 4.5, point.chosen));
  }

  const labelBoxes = [];
  const sorted = [...drawn].sort((a, b) => a.cy - b.cy || a.cx - b.cx);
  for (const point of sorted) {
    const text = `${RULE_LABELS[point.rule]}${point.chosen ? ' (chosen)' : ''}`;
    const width = text.length * 6.2;
    const height = 13;
    const offsets = [
      [9, -8, 'start'],
      [-9, -8, 'end'],
      [9, 14, 'start'],
      [-9, 14, 'end'],
      [0, -15, 'middle'],
      [0, 20, 'middle'],
    ];
    let placed = null;
    for (const [dx, dy, anchor] of offsets) {
      let x1;
      let x2;
      if (anchor === 'start') {
        x1 = point.cx + dx;
        x2 = x1 + width;
      } else if (anchor === 'end') {
        x2 = point.cx + dx;
        x1 = x2 - width;
      } else {
        x1 = point.cx + dx - width / 2;
        x2 = point.cx + dx + width / 2;
      }
      const y1 = point.cy + dy - height;
      const y2 = point.cy + dy + 2;
      const box = { x1, x2, y1, y2 };
      if (x1 < left - 4 || x2 > left + plotW + 4 || y1 < 12 || y2 > top + plotH + 8) continue;
      if (labelBoxes.some((other) => boxesOverlap(box, other))) continue;
      placed = { dx, dy, anchor, box };
      break;
    }
    if (!placed) {
      placed = { dx: 9, dy: -8, anchor: 'start', box: { x1: 0, x2: 0, y1: 0, y2: 0 } };
    }
    labelBoxes.push(placed.box);
    const labelX = point.cx + placed.dx;
    const labelY = point.cy + placed.dy;
    svg.append(
      svgEl(
        'text',
        {
          class: `chart-point-label${point.chosen ? ' chosen' : ''}`,
          x: labelX.toFixed(2),
          y: labelY.toFixed(2),
          'text-anchor': placed.anchor,
        },
        text,
      ),
    );
  }

  els.yearRulesDesc.textContent = VALID_RULES.map((rule) => {
    const r = results[rule];
    return (
      `${RULE_LABELS[rule]}${rule === y.rule ? ' (chosen)' : ''}: ` +
      `${(r.share * 100).toFixed(1)} % solar share, ${formatPeak(r.peakKw)} kW highest grid power`
    );
  }).join('; ') + '.';
}

function updateYearDisplay() {
  const y = state.year;
  const results = y.results;
  if (!results || !results[y.rule] || !state.data.carDays) return;
  const chosen = results[y.rule];
  els.statYearShare.textContent = (chosen.share * 100).toFixed(1);
  els.statYearPeak.textContent = formatPeak(chosen.peakKw);
  els.statYearGrid.textContent = Math.round(chosen.gridEnergyKwh).toLocaleString('en-US');
  els.statYearPlugs.textContent = String(maxConcurrent(state.data.carDays.days, y.stay));
  const day = pickYearDay(chosen.days, y.selectedDay);
  updateDayButtons();
  renderYearDayChart(day);
  renderRulesChart(results);
  els.yearExplain.textContent = buildExplain(results);
}

function bindYearControls() {
  els.cityFieldset.addEventListener('change', (event) => {
    if (event.target.name !== 'city') return;
    state.year.city = event.target.value;
    state.year.token += 1;
    window.clearTimeout(state.year.timer);
    computeYear();
  });
  els.ruleFieldset.addEventListener('change', (event) => {
    if (event.target.name !== 'rule') return;
    state.year.rule = event.target.value;
    state.year.token += 1;
    window.clearTimeout(state.year.timer);
    computeYear();
  });
  els.stayFieldset.addEventListener('change', (event) => {
    if (event.target.name !== 'stay') return;
    state.year.stay = event.target.value;
    state.year.token += 1;
    window.clearTimeout(state.year.timer);
    computeYear();
  });
  els.yearKwp.addEventListener('input', () => {
    const value = Number(els.yearKwp.value);
    state.year.kwp = value;
    els.yearKwpValue.textContent = `${value} kWp`;
    scheduleYearCompute(60);
  });
  els.daySunniest.addEventListener('click', () => {
    state.year.selectedDay = 'sunniest';
    if (state.year.results) updateYearDisplay();
    else updateDayButtons();
  });
  els.dayWorst.addEventListener('click', () => {
    state.year.selectedDay = 'worst';
    if (state.year.results) updateYearDisplay();
    else updateDayButtons();
  });
}

// ---------------------------------------------------------------------------
// View switching, resize and start
// ---------------------------------------------------------------------------

function setView(view) {
  if (state.view === view) return;
  if (state.view === 'game' && state.game.running) pauseGame(false);
  state.view = view;
  const isGame = view === 'game';
  state.view = view;
  els.body.classList.toggle('view-game', isGame);
  els.body.classList.toggle('view-year', !isGame);
  els.gameView.hidden = !isGame;
  els.yearView.hidden = isGame;
  els.viewGame.setAttribute('aria-pressed', isGame ? 'true' : 'false');
  els.viewYear.setAttribute('aria-pressed', isGame ? 'false' : 'true');
  if (isGame) {
    renderGameChart();
  } else if (state.year.results) {
    updateYearDisplay();
  } else {
    computeYear();
  }
}

function bindViewControls() {
  els.viewGame.addEventListener('click', () => setView('game'));
  els.viewYear.addEventListener('click', () => setView('year'));
  els.dataRetry.addEventListener('click', () => {
    showDataError(false);
    if (state.view === 'game') loadGameData(true);
    else computeYear();
  });
  let resizeRaf = 0;
  window.addEventListener('resize', () => {
    cancelAnimationFrame(resizeRaf);
    resizeRaf = requestAnimationFrame(() => {
      if (state.view === 'game') renderGameChart();
      else if (state.year.results) updateYearDisplay();
    });
  });
}

function init() {
  bindViewControls();
  bindGameControls();
  bindYearControls();
  applyReducedMotion();
  updateButtons();
  els.gridPowerValue.textContent = `${els.gridPower.value} kW`;
  els.yearKwpValue.textContent = `${els.yearKwp.value} kWp`;
  loadGameData(false);
}

init();
