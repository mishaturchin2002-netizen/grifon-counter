import { LineCounter } from './line-counter.js?v=10';

const canvas = document.querySelector('#view');
const ctx = canvas.getContext('2d');
const controls = document.querySelector('#scenario-buttons');
const status = document.querySelector('#status');
const playButton = document.querySelector('#replay');
const pauseButton = document.querySelector('#pause');
const stepButton = document.querySelector('#step');
const zone = document.querySelector('#zone');
const initial = document.querySelector('#initial');
const mask = document.querySelector('#mask');
const maskLabel = document.querySelector('#mask-label');
const progress = document.querySelector('#frame-progress');
const trails = new Map();
let unreliable = false;
let selected, timer, counter, index, settings, scenarios, points = [];
let ins = 0, outs = 0;
let events = [];
const names = {in: 'Вход', out: 'Выход'};

function render() {
  ctx.fillStyle = '#0c1e35';
  ctx.fillRect(0, 0, 760, 400);
  ctx.fillStyle = '#143858';
  ctx.fillRect(380, 55, 355, 290);
  ctx.strokeStyle = '#274565';
  ctx.beginPath();
  for (let x = 40; x < 760; x += 40) { ctx.moveTo(x, 60); ctx.lineTo(x, 385); }
  for (let y = 70; y < 400; y += 40) { ctx.moveTo(25, y); ctx.lineTo(735, y); }
  ctx.stroke();
  const radius = Number(zone.value);
  ctx.fillStyle = '#f6cf6638';
  ctx.fillRect(380 - radius, 70, radius * 2, 260);
  ctx.fillStyle = '#f6cf66';
  ctx.fillRect(378, 70, 4, 260);
  ctx.font = 'bold 24px system-ui';
  ctx.fillStyle = '#c5ecff';
  ctx.fillText('СНАРУЖИ', 31, 41);
  ctx.fillText('ВНУТРИ', 411, 41);
  if (mask.checked) {
    ctx.fillStyle = '#f17e6848';
    ctx.strokeStyle = '#ff9b8d';
    for (const vertices of selected?.excludes ?? []) {
      ctx.beginPath();
      ctx.moveTo(...vertices[0]);
      for (const point of vertices.slice(1)) ctx.lineTo(...point);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }
  }
  for (const [id, x, y] of points) {
    const history = trails.get(id) ?? [];
    if (history.length > 1) {
      ctx.strokeStyle = '#79bac3';
      ctx.beginPath();
      ctx.moveTo(...history[0]);
      for (const point of history.slice(1)) ctx.lineTo(...point);
      ctx.stroke();
    }
    const color = id === 1 ? '#6bdbff' : '#b5eb89';
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.strokeRect(x - 23, y - 31, 46, 62);
    ctx.lineWidth = 1;
    ctx.fillStyle = color;
    ctx.font = 'bold 19px system-ui';
    ctx.fillText('ID ' + id, x - 22, y - 39);
    ctx.beginPath(); ctx.arc(x, y, 8, 0, Math.PI * 2); ctx.fill();
  }
}

function update() {
  document.querySelector('#ins').textContent = ins;
  document.querySelector('#outs').textContent = outs;
  const knownInitial = initial.value !== '' && initial.validity.valid;
  const balance = Number(initial.value) + ins - outs;
  if (knownInitial && balance < 0) unreliable = true;
  document.querySelector('#inside').textContent = knownInitial && !unreliable ? balance : '—';
  document.querySelector('#balance-note').textContent = !knownInitial ? 'Начальная загрузка неизвестна.' :
    (unreliable ? 'Выходов больше расчётного баланса. Загрузка неизвестна.' : '');
  progress.max = selected?.frames.length ?? 1;
  progress.value = index;
  document.querySelector('#log').replaceChildren(...events.slice(-8).reverse().map(text => {
    const row = document.createElement('li');
    row.textContent = text;
    return row;
  }));
}

function stop() {
  clearTimeout(timer);
  timer = undefined;
  pauseButton.disabled = true;
  playButton.disabled = !selected;
}

function advance() {
  const {time, points: next} = selected.frames[index];
  points = next;
  const visible = new Set(points.map(([id]) => id));
  for (const id of trails.keys()) if (!visible.has(id)) trails.delete(id);
  for (const [id, x, y] of points) trails.set(id, [...(trails.get(id) ?? []), [x, y]].slice(-8));
  counter.expire(time);
  for (const [id, x, y] of points) {
    const result = counter.update(id, [x, y], time);
    if (result === 'in') ins++;
    if (result === 'out') outs++;
    if (result) events.push(time.toFixed(1) + ' с · ID ' + id + ' · ' + names[result]);
  }
  index++;
  render();
  update();
  status.textContent = index + ' / ' + selected.frames.length + ' кадров · ' + selected.name;
  if (index === selected.frames.length) {
    stop();
    stepButton.disabled = true;
    playButton.textContent = 'Повторить';
    status.textContent = 'Готово · ' + selected.name;
    return false;
  }
  return true;
}

function play() {
  if (index === selected.frames.length) choose(selected);
  stop();
  playButton.disabled = true;
  pauseButton.disabled = false;
  function tick() {
    if (advance()) timer = setTimeout(tick, 210);
  }
  tick();
}

function choose(scenario, newScenario = false) {
  stop();
  selected = scenario;
  points = [];
  index = ins = outs = 0;
  events = [];
  trails.clear();
  unreliable = false;
  if (newScenario) initial.value = scenario.id === 'out' ? 1 : 0;
  maskLabel.hidden = !scenario.excludes;
  counter = new LineCounter({...settings, zone: Number(zone.value), excludes: mask.checked ? scenario.excludes : []});
  for (const button of controls.querySelectorAll('button')) {
    button.setAttribute('aria-pressed', String(button.dataset.id === selected.id));
  }
  document.querySelector('#scenario-description').textContent = scenario.description;
  stepButton.disabled = false;
  playButton.disabled = false;
  playButton.textContent = 'Воспроизвести';
  status.textContent = 'Готово к запуску.';
  render();
  update();

}

try {
  const response = await fetch('scenarios.json');
  if (!response.ok) throw new Error('Cannot read scenarios');
  ({settings, scenarios} = await response.json());
  for (const scenario of scenarios) {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.id = scenario.id;
    button.textContent = scenario.name;
    button.addEventListener('click', () => choose(scenario, true));
    controls.append(button);
  }
  stepButton.addEventListener('click', () => { stop(); advance(); });
  playButton.addEventListener('click', play);
  pauseButton.addEventListener('click', () => {
    stop();
    playButton.textContent = 'Продолжить';
    status.textContent = 'Пауза · кадр ' + index + ' из ' + selected.frames.length;
  });
  document.querySelector('#reset').addEventListener('click', () => choose(selected));
  zone.addEventListener('input', () => {
    document.querySelector('#zone-value').textContent = zone.value + ' px';
    choose(selected);
  });
  mask.addEventListener('change', () => choose(selected));
  initial.addEventListener('change', () => choose(selected));
  zone.disabled = false;
  initial.disabled = false;
  mask.disabled = false;
  document.querySelector('#reset').disabled = false;
  choose(scenarios[0], true);
} catch (error) {
  status.textContent = 'Не удалось загрузить сценарии. Откройте симулятор по адресу опубликованного сайта.';
  console.error(error);
}

