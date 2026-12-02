const picker = document.querySelector('#engine-picker');
const body = document.querySelector('#engine-rows');
const status = document.querySelector('#engine-status');
const fmt = new Intl.NumberFormat('ru-RU', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const short = new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 1});
const overview = body.cloneNode(true);

async function setup() {
  const response = await fetch('v3-results.json');
  if (!response.ok) return;
  const {engine_runs: runs} = await response.json();
  const modes = [...new Set(runs.map(row => row.name))];
  const names = ['Все движки', ...modes];
  const buttons = names.map((name, index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = name;
    button.setAttribute('aria-pressed', String(index === 0));
    button.addEventListener('click', () => select(index));
    return button;
  });

  function select(index) {
    buttons.forEach((button, i) => button.setAttribute('aria-pressed', String(i === index)));
    if (index === 0) {
      body.replaceChildren(...overview.cloneNode(true).children);
      status.textContent = 'Два прогона на движок. Скорость заметно менялась между повторами.';
      return;
    }
    const selected = runs.filter(row => row.name === names[index]);
    body.replaceChildren(...selected.map(run => {
      const row = document.createElement('tr');
      const title = document.createElement('th');
      title.scope = 'row';
      title.textContent = names[index] + ' · прогон ' + run.repeat;
      row.append(title);
      for (const value of [fmt.format(run.processing_fps), fmt.format(run.frame_p95_ms),
                           short.format(run.process_cpu_pct) + '%', short.format(run.peak_sampled_rss_mib)]) {
        row.insertCell().textContent = value;
      }
      return row;
    }));
    status.textContent = 'В обоих прогонах 4 входа и 4 выхода. На каждом обработано 422 кадра.';
  }
  picker.replaceChildren(...buttons);
  picker.hidden = false;
}

setup().catch(() => {});
