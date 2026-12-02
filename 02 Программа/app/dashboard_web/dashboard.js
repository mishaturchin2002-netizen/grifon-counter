const form = document.querySelector("#filters");
const status = document.querySelector("#status");
const results = document.querySelector("#results");
const summary = document.querySelector("#summary");
const liveInfo = document.querySelector("#live-info");
const filterPanel = document.querySelector("#filter-panel");
const download = document.querySelector("#export");
const downloadCsv = document.querySelector("#export-csv");
const numbers = new Intl.NumberFormat("ru-RU");
const access = document.querySelector("#access");
let key = localStorage.getItem("grifonAccessKey") || "";
let exportParams;
let currentRequest;
let plottedData;
const period = document.querySelector("#chart-period");
const initialFilters = new URLSearchParams(location.search);
const modeFromUrl = initialFilters.get("mode");
if (["test", "demo"].includes(modeFromUrl)) form.elements.mode.value = modeFromUrl;
const sessionFromUrl = initialFilters.get("session");
if (sessionFromUrl && /^[a-z0-9-]{1,80}$/i.test(sessionFromUrl)) {
    form.elements.session.add(new Option(sessionFromUrl, sessionFromUrl));
    form.elements.session.value = sessionFromUrl;
}
period.addEventListener("change", () => { if (plottedData) renderChart(plottedData); });

function headers() {
    return key ? {"X-Grifon-Key": key} : {};
}

access.addEventListener("submit", event => {
    event.preventDefault();
    key = access.elements.key.value.trim();
    refresh();
});

download.addEventListener("click", () => exportFile(download, "excel", "grifon.xlsx"));
downloadCsv.addEventListener("click", () => exportFile(downloadCsv, "csv", "grifon-events.csv"));

async function exportFile(button, format, name) {
    if (!exportParams) return;
    button.disabled = true;
    try {
        const response = await fetch(`/api/${format}?${exportParams}`, {headers: headers()});
        if (!response.ok) throw new Error(await response.text());
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement("a");
        link.href = url;
        link.download = name;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 30000);
    } catch (error) {
        status.textContent = error.message;
    } finally {
        button.disabled = false;
    }
}

function text(id, value) {
    document.getElementById(id).textContent = value;
}

function options(select, values, title) {
    const selected = select.value;
    select.replaceChildren(new Option(title, ""), ...values.map(value => new Option(value, value)));
    select.value = values.includes(selected) ? selected : "";
}

function formatTime(value) {
    const [date, time] = value.split(" ");
    return date.split("-").reverse().join(".") + " " + time.split(".")[0];
}

function renderLive(live, demo) {
    liveInfo.hidden = live == null;
    if (!live) return;
    const parts = [];
    if (live.place) parts.push(live.place);
    if (live.state === "adjusting") parts.push("Ручная сверка загрузки");
    else if (live.state === "reconnecting") parts.push("Переподключаем камеру");
    else if (!live.active) parts.push("Счётчик не запущен");
    else if (live.sources > 1) parts.push("Запущено несколько источников. Выберите место.");
    else if (live.inside == null) parts.push("Камера подключена. Число людей внутри неизвестно");
    else {
        parts.push(demo ? "Пример статуса камеры" : "Камера подключена", "Оценка внутри: " + numbers.format(live.inside));
        if (live.capacity != null) {
            parts.push("Вместимость: " + numbers.format(live.capacity) + " · " + numbers.format(Math.round(100 * live.inside / live.capacity)) + "% заполнено");
            if (live.inside > live.capacity) parts.push("Вместимость превышена");
        }
    }
    if (live.updated) parts.push("Обновлено " + new Date(live.updated * 1000).toLocaleTimeString("ru-RU"));
    liveInfo.textContent = parts.join(" · ");
    liveInfo.classList.toggle("over-capacity", live.capacity != null && live.inside > live.capacity);
}

function render(data) {
    renderLive(data.live, data.mode === "demo");
    if (data.mode === "demo") {
        liveInfo.hidden = false;
        liveInfo.textContent = "Демонстрационные данные" + (data.live?.active ? " · " + liveInfo.textContent : "");
    }
    const adjustments = data.corrections.map(row => {
        const item = document.createElement("li");
        item.textContent = formatTime(row.time) + " · " + row.place + " · " +
            (row.previous ?? "неизвестно") + " → " + row.corrected + " · " + row.reason;
        return item;
    });
    document.querySelector("#corrections").replaceChildren(...adjustments);
    document.querySelector("#corrections-panel").hidden = adjustments.length === 0;
    const issues = data.diagnostics.map(issue => {
        const item = document.createElement("li");
        item.textContent = [formatTime(issue.time), issue.place, issue.message].join(" · ");
        return item;
    });
    document.querySelector("#diagnostics").replaceChildren(...issues);
    document.querySelector("#diagnostics-panel").hidden = issues.length === 0;
    options(form.elements.place, data.places, "Все места");
    options(form.elements.session, data.sessions, "Все сеансы");
    text("incoming", numbers.format(data.incoming));
    text("outgoing", numbers.format(data.outgoing));
    text("peak", data.peak === null ? "—" : numbers.format(data.peak));
    text("average", data.average == null ? "—" : numbers.format(data.average));
    text("event-count", data.event_count > data.events.length
        ? `Показаны последние ${data.events.length} из ${data.event_count}. Excel содержит все строки.`
        : `Записей: ${numbers.format(data.event_count)}`);

    const events = document.querySelector("#events");
    const rows = data.events.map(event => {
        const row = document.createElement("tr");
        for (const value of [formatTime(event.time), event.place,
             event.direction === "in" ? "Вход" : "Выход", event.inside ?? "—", event.track ?? "—", event.session]) {
            row.insertCell().textContent = value;
        }
        return row;
    });
    events.replaceChildren(...rows);

    plottedData = data;
    renderChart(data);
    renderOccupancy(data);
    const compare = document.querySelector("#comparison");
    compare.hidden = data.previous == null && data.place_totals.length < 2;
    text("previous-period", data.previous == null ? "" :
        "Выбранный период: " + data.incoming + " входов, " + data.outgoing +
        " выходов. Предыдущий период той же длины: " + data.previous.incoming +
        " входов, " + data.previous.outgoing + " выходов.");
    document.querySelector("#place-comparison").replaceChildren(...(data.place_totals.length > 1 ? data.place_totals : [])
        .map(row => {
            const li = document.createElement("li");
            li.textContent = row.place + " · " + row.incoming + " входов, " + row.outgoing + " выходов";
            return li;
        }));
}

function renderOccupancy(data) {
    const chart = document.querySelector("#load-chart");
    const notes = [];
    if (data.peak_time) notes.push("Пик: " + data.peak + " · " + formatTime(data.peak_time));
    if (data.above_capacity_s != null) notes.push("Сверх вместимости: " + numbers.format(data.above_capacity_s / 60) + " мин.");
    text("load-details", notes.join(" · "));
    const series = data.series;
    chart.hidden = !series.some(row => row.inside != null);
    if (chart.hidden) {
        text("load-range", "Для графика выберите один сеанс с известной загрузкой.");
        return;
    }
    text("load-range", formatTime(series[0].time) + " — " + formatTime(series.at(-1).time) +
        ". Пробелы отмечают интервалы с неизвестной загрузкой.");
    const width = chart.width = Math.max(240, chart.clientWidth);
    const ctx = chart.getContext("2d");
    const peak = Math.max(1, ...series.map(row => row.inside ?? 0));
    const time = row => Date.parse(row.time.replace(" ", "T"));
    const first = time(series[0]);
    const span = Math.max(1, time(series.at(-1)) - first);
    ctx.strokeStyle = "#d0e2ed";
    ctx.beginPath();
    ctx.moveTo(4, 129);
    ctx.lineTo(width - 4, 129);
    ctx.stroke();
    ctx.strokeStyle = "#155e85";
    ctx.lineWidth = 2;
    let last = null;
    for (const row of series) {
        const x = 4 + (width - 8) * (time(row) - first) / span;
        const y = 126 - 114 * (row.inside ?? 0) / peak;
        if (last) {
            ctx.beginPath();
            ctx.moveTo(...last);
            ctx.lineTo(x, last[1]);
            if (row.inside != null) ctx.lineTo(x, y);
            ctx.stroke();
        }
        last = row.inside == null ? null : [x, y];
        if (last) {
            ctx.fillStyle = "#155e85";
            ctx.fillRect(x - 1.5, y - 1.5, 3, 3);
        }
    }
}
window.addEventListener("resize", () => { if (plottedData) renderOccupancy(plottedData); });

function renderChart(data) {
    const values = data[period.value];
    const chart = document.querySelector("#hourly");
    const max = values.reduce((peak, row) => Math.max(peak, row.incoming, row.outgoing), 1);
    chart.replaceChildren();
    for (const row of values) {
        const item = document.createElement("div");
        item.className = "hour";
        const time = document.createElement("span");
        time.textContent = period.value === "daily" ? formatTime(row.time).split(" ")[0] : formatTime(row.time).slice(0, 16);
        const bars = document.createElement("div");
        bars.setAttribute("aria-hidden", "true");
        for (const [count, style] of [[row.incoming, "bar"], [row.outgoing, "bar out"]]) {
            const bar = document.createElement("div");
            bar.className = style;
            const fill = document.createElement("i");
            fill.style.width = `${100 * count / max}%`;
            bar.append(fill);
            bars.append(bar);
        }
        const counts = document.createElement("small");
        counts.textContent = `+${row.incoming} вход / ${row.outgoing} выход`;
        item.append(time, bars, counts);
        chart.append(item);
    }
    if (!values.length) chart.textContent = "За выбранный период проходов нет.";
}

async function refresh() {
    currentRequest?.abort();
    const request = new AbortController();
    currentRequest = request;
    const params = new URLSearchParams(new FormData(form));
    status.textContent = "Обновляем данные…";
    download.hidden = true;
    downloadCsv.hidden = true;
    try {
        const response = await fetch(`/api/data?${params}`, {signal: request.signal, headers: headers()});
        if (response.status === 401) {
            access.hidden = false;
            results.hidden = true;
            summary.hidden = true;
            liveInfo.hidden = true;
            filterPanel.hidden = true;
            status.textContent = key ? "Ключ не подошёл. Проверьте окно запуска панели." : await response.text();
            localStorage.removeItem("grifonAccessKey");
            return;
        }
        if (!response.ok) throw new Error(await response.text());
        const data = await response.json();
        if (request.signal.aborted) return;
        render(data);
        if (key) localStorage.setItem("grifonAccessKey", key);
        access.hidden = true;
        if (request.signal.aborted) return;
        results.hidden = false;
        summary.hidden = false;
        filterPanel.hidden = false;
        exportParams = params;
        download.hidden = false;
        downloadCsv.hidden = false;
        status.textContent = "";
    } catch (error) {
        if (request.signal.aborted) return;
        results.hidden = true;
        summary.hidden = true;
        liveInfo.hidden = true;
        status.textContent = error.message;
    } finally {
        if (currentRequest === request) currentRequest = undefined;
    }
}

form.addEventListener("submit", event => { event.preventDefault(); refresh(); });
form.addEventListener("reset", () => setTimeout(refresh, 0));
form.addEventListener("change", event => {
    if (event.target.name === "mode") form.elements.place.value = "";
    if (["mode", "place"].includes(event.target.name)) form.elements.session.value = "";
    refresh();
});
refresh();



function localDay(date) {
    const pad = number => String(number).padStart(2, "0");
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

for (const preset of document.querySelectorAll("[data-days]")) {
    preset.addEventListener("click", () => {
        const end = new Date();
        const start = new Date(end);
        start.setDate(end.getDate() - Number(preset.dataset.days) + 1);
        form.elements.from.value = `${localDay(start)}T00:00`;
        form.elements.to.value = `${localDay(end)}T23:59`;
        refresh();
    });
}

setInterval(() => {
    if (exportParams && access.hidden && !currentRequest && !document.hidden &&
        !form.contains(document.activeElement)) refresh();
}, 15000);
