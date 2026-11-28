'use strict';

const canvas = document.querySelector('#view');
const ctx = canvas.getContext('2d');
const buttons = [...document.querySelectorAll('[data-run]')];
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const state = { ins: 0, outs: 0, busy: false, frame: 0, history: [] };

function render(x, y, label) {
  ctx.fillStyle = '#0c1e35';
  ctx.fillRect(0, 0, 760, 400);
  ctx.fillStyle = '#112a43';
  ctx.fillRect(380, 45, 350, 320);
  ctx.strokeStyle = '#203d58';
  for (let i = 40; i < 760; i += 40) {
    ctx.beginPath(); ctx.moveTo(i, 45); ctx.lineTo(i, 365); ctx.stroke();
  }
  for (let i = 45; i <= 365; i += 40) {
    ctx.beginPath(); ctx.moveTo(30, i); ctx.lineTo(730, i); ctx.stroke();
  }
  ctx.fillStyle = '#f6cf661c';
  ctx.fillRect(359, 46, 42, 318);
  ctx.strokeStyle = '#f6cf66';
  ctx.lineWidth = 3;
  ctx.beginPath(); ctx.moveTo(380, 46); ctx.lineTo(380, 364); ctx.stroke();
  ctx.lineWidth = 1;
  ctx.font = '600 21px system-ui';
  ctx.fillStyle = '#bfd9f0';
  ctx.fillText('СНАРУЖИ', 46, 31);
  ctx.fillText('ВНУТРИ', 410, 31);
  if (label) {
    ctx.strokeStyle = '#9de0ff';
    ctx.lineWidth = 3;
    ctx.strokeRect(x - 35, y - 49, 70, 112);
    ctx.lineWidth = 1;
    ctx.fillStyle = '#9de0ff';
    ctx.fillText(label, x - 34, y - 59);
    ctx.beginPath(); ctx.arc(x, y - 20, 12, 0, 2 * Math.PI); ctx.fill();
    ctx.beginPath(); ctx.roundRect(x - 18, y - 4, 36, 45, 12); ctx.fill();
    ctx.fillStyle = '#f6cf66';
    ctx.beginPath(); ctx.arc(x, y + 7, 5, 0, 2 * Math.PI); ctx.fill();
  }
}

function update(message) {
  const values = { ins: state.ins, outs: state.outs, inside: state.ins - state.outs };
  for (const [id, number] of Object.entries(values)) document.getElementById(id).textContent = number;
  for (const button of buttons) {
    button.disabled = state.busy || (button.dataset.run === 'out' && values.inside === 0);
  }
  document.querySelector('#status').textContent = message;
  document.querySelector('#log').replaceChildren(...state.history.map(event => {
    const item = document.createElement('li');
    item.textContent = event;
    return item;
  }));
}

function run(direction) {
  if (state.busy || (direction === 'out' && state.ins === state.outs)) return;
  const paths = { in: [135, 625], out: [625, 135], near: [135, 335] };
  const [startX, endX] = paths[direction];
  const duration = reducedMotion.matches ? 0 : 950;
  const start = performance.now();
  const id = direction === 'out' ? state.outs + 1 : state.ins + 1;
  state.busy = true;
  update('Отслеживаем движение…');
  function step(time) {
    const progress = duration ? Math.min(Math.max((time - start) / duration, 0), 1) : 1;
    const y = direction === 'near' ? 150 + 92 * progress : 205;
    render(startX + (endX - startX) * progress, y, direction === 'near' ? 'Трек' : 'ID ' + id);
    if (progress < 1) {
      state.frame = requestAnimationFrame(step);
      return;
    }
    if (direction === 'in') state.ins++;
    if (direction === 'out') state.outs++;
    const messages = { in: 'Вход засчитан.', out: 'Выход засчитан.', near: 'Линия не пересечена. Счётчики прежние.' };
    state.history = [messages[direction], ...state.history].slice(0, 4);
    state.busy = false;
    update(messages[direction]);
  }
  state.frame = requestAnimationFrame(step);
}

buttons.forEach(button => button.addEventListener('click', () => run(button.dataset.run)));
document.querySelector('#reset').addEventListener('click', () => {
  cancelAnimationFrame(state.frame);
  Object.assign(state, { ins: 0, outs: 0, busy: false, frame: 0, history: [] });
  render();
  update('Сеанс начат. Площадка пуста.');
});
render();
update('Сеанс начат. Площадка пуста. Чтобы показать выход, сначала нажмите «Войти».');

