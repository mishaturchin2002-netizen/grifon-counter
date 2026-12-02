import csv
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime
from html import escape
from pathlib import Path
from uuid import uuid4


from project_paths import DATA
FIELDS = ["timestamp", "attraction", "track_id", "direction", "entered", "exited", "inside"]


@contextmanager
def session(attraction, folder=DATA):
    folder = folder / f"{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}"
    folder.mkdir(parents=True)
    with (folder / "events.csv").open("x", encoding="utf-8-sig", newline="") as events, (
        folder / "load.csv"
    ).open("x", encoding="utf-8-sig", newline="") as load:
        event_writer = csv.writer(events)
        load_writer = csv.writer(load)
        event_writer.writerow(FIELDS)
        load_writer.writerow(FIELDS[:2] + FIELDS[4:])
        events.flush()
        load.flush()

        def record(totals, track_id=None, direction=None):
            prefix = [datetime.now().astimezone().isoformat(timespec="seconds"), attraction]
            if direction is None:
                load_writer.writerow(prefix + list(totals))
                load.flush()
            else:
                event_writer.writerow(prefix + [track_id, direction] + list(totals))
                events.flush()

        print(f"Statistics: {folder}", flush=True)
        yield record



def summarize(paths):
    hourly = defaultdict(lambda: [0, 0])
    peak = defaultdict(int)
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                attraction = row.get("attraction")
                if not attraction or not row.get("timestamp"):
                    continue
                try:
                    time = datetime.fromisoformat(row["timestamp"])
                    if row.get("inside"):
                        peak[attraction] = max(peak[attraction], int(row["inside"]))
                except ValueError:
                    continue
                if row.get("direction") in ("in", "out"):
                    hour = time.replace(minute=0, second=0, microsecond=0).isoformat(timespec="minutes")
                    hourly[hour, attraction][row["direction"] == "out"] += 1
    return hourly, peak


def render_summary(hourly, peak):
    maximum = max((max(counts) for counts in hourly.values()), default=1)
    rows = []
    for (hour, attraction), (entered, exited) in sorted(hourly.items()):
        rows.append(f"<tr><td>{escape(hour)}</td><td>{escape(attraction)}</td>"
                    f"<td>{entered} <meter max='{maximum}' value='{entered}'></meter></td>"
                    f"<td>{exited} <meter max='{maximum}' value='{exited}'></meter></td></tr>")
    peaks = "".join(f"<li>{escape(name)} — {count}</li>" for name, count in sorted(peak.items()))
    table = "".join(rows) or '<tr><td colspan="4">Проходов пока нет</td></tr>'
    entered = sum(counts[0] for counts in hourly.values())
    exited = sum(counts[1] for counts in hourly.values())
    return f"""
<p>Входы: <strong>{entered}</strong> · Выходы: <strong>{exited}</strong></p>
<h2>Максимум внутри по журналам</h2><ul>{peaks or '<li>Нет данных</li>'}</ul>
<h2>Проходы по часам</h2>
<table><thead><tr><th>Час</th><th>Аттракцион</th><th>Входы</th><th>Выходы</th></tr>
</thead><tbody>{table}</tbody></table>"""


def build_report(folder=DATA):
    folder.mkdir(parents=True, exist_ok=True)
    sessions = defaultdict(list)
    for path in sorted(folder.glob("*/events.csv")) + sorted(folder.glob("*/load.csv")):
        sessions[path.parent].append(path)

    hourly = defaultdict(lambda: [0, 0])
    peak = defaultdict(int)
    options = ['<option value="all">Все сеансы</option>']
    panels = []
    for index, directory in enumerate(sorted(sessions, reverse=True)):
        session_hourly, session_peak = summarize(sessions[directory])
        for key, (entered, exited) in session_hourly.items():
            hourly[key][0] += entered
            hourly[key][1] += exited
        for attraction, count in session_peak.items():
            peak[attraction] = max(peak[attraction], count)
        options.append(f'<option value="{index}">{escape(directory.name)}</option>')
        if len(sessions) == 1:
            continue
        panels.append(f'<section data-session="{index}" hidden>'
                      f'{render_summary(session_hourly, session_peak)}</section>')

    # A single session and the combined view share the same summary.
    shared = ' data-single="0"' if len(sessions) == 1 else ""
    target = folder / "report.html"
    temporary = folder / f".report-{uuid4().hex}.tmp"
    temporary.write_text(f"""<!doctype html>
<html lang="ru"><meta charset="utf-8"><title>Грифон — отчёт</title>
<style>body{{font:16px system-ui;margin:2rem}}table{{border-collapse:collapse}}
td,th{{padding:.5rem 1rem;border-bottom:1px solid #aaa;text-align:left}}</style>
<h1>Загрузка аттракционов</h1>
<label for="session">Сеанс</label>
<select id="session">{''.join(options)}</select>
<section data-session="all"{shared}>{render_summary(hourly, peak)}</section>
{''.join(panels)}
<script>
const sessionSelect = document.getElementById("session");
function showSession() {{
    for (const panel of document.querySelectorAll("[data-session]")) {{
        const selected = sessionSelect.value;
        panel.hidden = panel.dataset.session !== selected && panel.dataset.single !== selected;
    }}
}}
sessionSelect.addEventListener("change", showSession);
showSession();
</script></html>""", encoding="utf-8")
    temporary.replace(target)
    return target
