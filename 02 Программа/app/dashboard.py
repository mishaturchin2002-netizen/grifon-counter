import argparse
import csv
import hmac
import io
from ipaddress import IPv4Address
import json
import secrets
import socket
import webbrowser
from collections import Counter
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from stats import DATA
from project_paths import SETTINGS


ROOT = Path(__file__).resolve().parent
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/dashboard.css": ("dashboard.css", "text/css; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/valley.webp": ("valley.webp", "image/webp"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
}


def read_logs(folder, filename):
    rows = []
    for path in sorted(folder.glob(f"*/{filename}")):
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if any(row.get(field) is None for field in ("timestamp", "attraction", "entered", "exited", "inside")):
                    continue
                rows.append(dict(time=datetime.fromisoformat(row["timestamp"]).replace(tzinfo=None),
                                 place=row["attraction"], session=path.parent.name,
                                 track=row.get("track_id"), direction=row.get("direction"),
                                 entered=int(row["entered"]), exited=int(row["exited"]), inside=int(row["inside"])))
    return sorted(rows, key=lambda row: row["time"], reverse=True)


def dashboard(query, data=DATA):
    mode = query.get("mode", "work")
    if mode not in ("work", "test"):
        raise ValueError("Неизвестный тип данных.")
    start = datetime.fromisoformat(query["from"]) if query.get("from") else None
    end = datetime.fromisoformat(query["to"]) + timedelta(minutes=1) if query.get("to") else None
    if any(value and value.tzinfo is not None for value in (start, end)):
        raise ValueError("Выберите местное время.")
    if start and end and start >= end:
        raise ValueError("Конец периода должен быть позже начала.")

    folder = data / "video-tests" if mode == "test" else data
    events = read_logs(folder, "events.csv")
    loads = read_logs(folder, "load.csv")
    places = sorted({row["place"] for row in events + loads})
    place = query.get("place")
    session_id = query.get("session")
    sessions = sorted({row["session"] for row in events + loads if not place or row["place"] == place}, reverse=True)

    def matches(row):
        return ((not place or row["place"] == place) and (not session_id or row["session"] == session_id)
                and (start is None or row["time"] >= start) and (end is None or row["time"] < end))

    events = [row for row in events if matches(row)]
    loads = [row for row in loads if matches(row)]
    counts = Counter(row["direction"] for row in events)
    hourly = {}
    for row in reversed(events):
        hour = row["time"].replace(minute=0, second=0, microsecond=0)
        bucket = hourly.setdefault(hour, dict(incoming=0, outgoing=0))
        bucket["incoming" if row["direction"] == "in" else "outgoing"] += 1
    return dict(mode=mode, places=places, sessions=sessions, events=events, loads=loads,
                incoming=counts["in"], outgoing=counts["out"],
                peak=max((row["inside"] for row in events + loads), default=None),
                hourly=[dict(time=time, **bucket) for time, bucket in hourly.items()])


def workbook(result, query):
    import xlsxwriter

    buffer = io.BytesIO()
    with xlsxwriter.Workbook(buffer, {"in_memory": True, "strings_to_formulas": False,
                                     "strings_to_urls": False}) as book:
        heading = book.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": "#173A35"})
        date = book.add_format({"num_format": "dd.mm.yyyy hh:mm:ss"})
        date_minute = book.add_format({"num_format": "dd.mm.yyyy hh:mm"})
        summary = book.add_worksheet("Сводка")
        summary.set_column("A:A", 26)
        summary.set_column("B:B", 37)
        summary.write_row(0, 0, ["Показатель", "Значение"], heading)
        for index, (label, value) in enumerate([
            ("Тип", "Видеотесты" if result["mode"] == "test" else "Рабочие сеансы"),
            ("Начало", datetime.fromisoformat(query["from"]) if query.get("from") else "Любое"),
            ("Конец включительно", datetime.fromisoformat(query["to"]) if query.get("to") else "Любое"),
            ("Место", query.get("place") or "Все места"), ("Сеанс", query.get("session") or "Все сеансы"),
            ("Входы", result["incoming"]), ("Выходы", result["outgoing"]),
            ("Пик по журналу", result["peak"]),
        ], start=1):
            summary.write(index, 0, label)
            summary.write(index, 1, value, date_minute if isinstance(value, datetime) else None)

        def sheet(name, headers, rows, widths, date_format=date):
            target = book.add_worksheet(name)
            target.freeze_panes(1, 0)
            for column, width in enumerate(widths):
                target.set_column(column, column, width)
            target.write_row(0, 0, headers, heading)
            for index, row in enumerate(rows, start=1):
                target.write(index, 0, row[0], date_format)
                target.write_row(index, 1, row[1:])
            target.autofilter(0, 0, len(rows), len(headers) - 1)

        sheet("По часам", ["Час", "Входы", "Выходы"],
              [(row["time"], row["incoming"], row["outgoing"]) for row in result["hourly"]],
              (23, 14, 14), date_minute)
        sheet("Проходы", ["Время", "Место", "Сеанс", "ID трека", "Направление", "Внутри"],
              [(row["time"], row["place"], row["session"], row["track"],
                "Вход" if row["direction"] == "in" else "Выход", row["inside"]) for row in result["events"]],
              (24, 35, 30, 13, 17, 12))
        sheet("Срезы загрузки", ["Время", "Место", "Сеанс", "Входы за сеанс", "Выходы за сеанс", "Внутри"],
              [(row["time"], row["place"], row["session"], row["entered"], row["exited"], row["inside"])
               for row in result["loads"]], (24, 35, 30, 18, 19, 12))
    return buffer.getvalue()


def handler_for(key=None):
    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def send_data(self, code, mime, payload, filename=None):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            url = urlsplit(self.path)
            query = {name: values[0] for name, values in parse_qs(url.query).items()}
            if url.path == "/help":
                content = (ROOT / "connection_guide.html").read_text(encoding="utf-8-sig")
                self.send_data(200, "text/html; charset=utf-8",
                               content.replace("dashboard_web/icon-192.png", "/icon-192.png").encode())
                return
            if url.path in ASSETS:
                name, mime = ASSETS[url.path]
                self.send_data(200, mime, (ROOT / "dashboard_web" / name).read_bytes())
                return
            if url.path not in ("/api/data", "/api/excel"):
                self.send_error(404)
                return
            if key and not hmac.compare_digest(self.headers.get("X-Grifon-Key", "").encode(), key.encode()):
                self.send_data(401, "text/plain; charset=utf-8", "Введите ключ из окна панели.".encode())
                return
            try:
                result = dashboard(query)
            except ValueError as error:
                self.send_data(400, "text/plain; charset=utf-8", str(error).encode())
                return
            if url.path == "/api/excel":
                self.send_data(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               workbook(result, query), "grifon.xlsx")
            else:
                result["event_count"] = len(result["events"])
                result["events"] = result["events"][:250]
                self.send_data(200, "application/json; charset=utf-8",
                               json.dumps(result, default=str, ensure_ascii=False).encode())

    return DashboardHandler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--wifi", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    host = "127.0.0.1"
    key = None
    if args.wifi:
        addresses = []
        for value in socket.gethostbyname_ex(socket.gethostname())[2]:
            address = IPv4Address(value)
            if address.is_private and not (address.is_loopback or address.is_link_local or address.is_unspecified):
                addresses.append(value)
        print("Local addresses:", ", ".join(sorted(set(addresses))) or "none")
        network_file = SETTINGS / "Локальный доступ" / "dashboard-network.json"
        saved = ""
        try:
            saved = json.loads(network_file.read_text(encoding="utf-8")).get("wifi_ipv4", "")
        except (OSError, ValueError, AttributeError):
            pass
        default = saved if saved in addresses else ""
        prompt = "Trusted Wi-Fi IPv4"
        if default:
            prompt += f" [{default}; Enter to reuse]"
        host = input(f"{prompt}: ").strip() or default
        if host not in addresses:
            parser.error("Choose a local address shown above.")
        key_file = SETTINGS / "Локальный доступ" / ".dashboard-access-key"
        try:
            with key_file.open("x", encoding="ascii") as stream:
                stream.write(secrets.token_urlsafe(18))
        except FileExistsError:
            pass
        key = key_file.read_text(encoding="ascii").strip()
        if len(key) < 20:
            parser.error("The saved access key is invalid.")
        print(f"Access key: {key}", flush=True)
    with ThreadingHTTPServer((host, args.port), handler_for(key)) as server:
        if args.wifi:
            from calibrate_line import write_config

            write_config(network_file, {"wifi_ipv4": host})
        local = f"http://{host}:{server.server_port}/"
        print(f"Open on PC or phone: {local}", flush=True)
        if not args.no_browser:
            webbrowser.open(local)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()



