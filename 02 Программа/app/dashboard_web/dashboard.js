const form = document.querySelector("#filters");
const status = document.querySelector("#status");
const results = document.querySelector("#results");
const summary = document.querySelector("#summary");
const filterPanel = document.querySelector("#filter-panel");
const download = document.querySelector("#export");
const numbers = new Intl.NumberFormat("ru-RU");
const access = document.querySelector("#access");
let key = localStorage.getItem("grifonAccessKey") || "";
let exportParams;
let currentRequest;

function headers() {
    return key ? {"X-Grifon-Key": key} : {};
}

access.addEventListener("submit", event => {
    event.preventDefault();
    key = access.elements.key.value.trim();
    refresh();
});

download.addEventListener("click", async () => {
    if (!exportParams) return;
    download.disabled = true;
    try {
        const response = await fetch(`/api/excel?${exportParams}`, {headers: headers()});
        if (!response.ok) throw new Error(await response.text());
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement("a");
        link.href = url;
        link.download = "grifon.xlsx";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 30000);
    } catch (error) {
        status.textContent = error.message;
    } finally {
        download.disabled = false;
    }
});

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
    return date.split("-").reverse().join(".") + " " + time;
}

function render(data) {
    options(form.elements.place, data.places, "Все места");
    options(form.elements.session, data.sessions, "Все сеансы");
    text("incoming", numbers.format(data.incoming));
    text("outgoing", numbers.format(data.outgoing));
    text("peak", data.peak === null ? "—" : numbers.format(data.peak));
    text("event-count", data.event_count > data.events.length
        ? `Показаны последние ${data.events.length} из ${data.event_count}. Excel содержит все строки.`
        : `Записей: ${numbers.format(data.event_count)}`);

    const events = document.querySelector("#events");
    const rows = data.events.map(event => {
        const row = document.createElement("tr");
        for (const value of [formatTime(event.time), event.place,
             event.direction === "in" ? "Вход" : "Выход", event.inside, event.track, event.session]) {
            row.insertCell().textContent = value;
        }
        return row;
    });
    events.replaceChildren(...rows);

    const chart = document.querySelector("#hourly");
    const max = data.hourly.reduce((peak, row) => Math.max(peak, row.incoming, row.outgoing), 1);
    chart.replaceChildren();
    for (const row of data.hourly) {
        const item = document.createElement("div");
        item.className = "hour";
        const time = document.createElement("span");
        time.textContent = formatTime(row.time).slice(0, -3);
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
    if (!data.hourly.length) chart.textContent = "За выбранный период проходов нет.";
}

async function refresh() {
    currentRequest?.abort();
    const request = new AbortController();
    currentRequest = request;
    const params = new URLSearchParams(new FormData(form));
    status.textContent = "Обновляем данные…";
    download.hidden = true;
    try {
        const response = await fetch(`/api/data?${params}`, {signal: request.signal, headers: headers()});
        if (response.status === 401) {
            access.hidden = false;
            results.hidden = true;
            summary.hidden = true;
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
        status.textContent = "";
    } catch (error) {
        if (request.signal.aborted) return;
        results.hidden = true;
        summary.hidden = true;
        status.textContent = error.message;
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
