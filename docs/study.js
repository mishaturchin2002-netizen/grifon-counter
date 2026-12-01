'use strict';

const form = document.querySelector('.study-controls');
const status = document.querySelector('#study-status');

async function init() {
  const response = await fetch('study-data.json');
  if (!response.ok) throw new Error('Cannot read study data');
  const rows = await response.json();
  function show() {
    const selection = Object.fromEntries(new FormData(form));
    const row = rows.find(candidate => Object.entries(selection)
      .every(([key, value]) => candidate[key] === Number(value)));
    if (!row) {
      status.textContent = 'Для выбранной комбинации нет измерения.';
      return;
    }
    document.querySelector('#study-matches').textContent = row.matches + ' / ' + row.total;
    document.querySelector('#study-extra').textContent = row.extra;
    document.querySelector('#study-missed').textContent = row.missed;
    document.querySelector('#study-gaps').textContent = row.gapMatches + ' / ' + row.gapTotal;
    status.textContent = 'Обычные прогоны: совпало ' + row.matches + ' из ' + row.total
      + ', пропущенных событий ' + row.missed + '.';
  }
  form.addEventListener('change', show);
  form.addEventListener('submit', event => event.preventDefault());
  show();
}
init().catch(() => {
  status.textContent = 'Данные не загрузились. В таблице показан базовый срез.';
  for (const select of form.querySelectorAll('select')) select.disabled = true;
});

