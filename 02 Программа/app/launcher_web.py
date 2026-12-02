import argparse
import json
import sqlite3
from pathlib import Path
import socket
import subprocess
import sys
import threading
import webbrowser
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit

from calibrate_line import write_config
from camera_status import overview

from dashboard import ROOT, handler_for
from project_paths import SETTINGS


HOST = "127.0.0.1"
PORT = 8967
ORIGIN = f"http://{HOST}:{PORT}"
ACTIONS = {"/start/counter": "counter.py", "/start/wifi": "dashboard.py"}
PAGES = {
    "/": ("launcher.html", "text/html; charset=utf-8"),
    "/launcher.css": ("launcher.css", "text/css; charset=utf-8"),
    "/launcher.js": ("launcher.js", "application/javascript; charset=utf-8"),
    "/valley.webp": ("valley.webp", "image/webp"),
}


def settings(config_path):
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    return {key: config[key] for key in ("conf", "snapshot_minutes")}


def save_settings(config_path, values):
    confidence = values["conf"]
    snapshots = values["snapshot_minutes"]
    if type(confidence) not in (int, float) or not 0.01 <= confidence <= 1:
        raise ValueError("Порог уверенности должен быть от 0,01 до 1.")
    if type(snapshots) is not int or not 1 <= snapshots <= 1440:
        raise ValueError("Интервал срезов должен быть целым числом от 1 до 1440 минут.")
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    config.update(conf=confidence, snapshot_minutes=snapshots)
    write_config(config_path, config)


def launcher_handler(spawn=subprocess.Popen, config_path=SETTINGS / "config.json", read_overview=overview):
    processes = {}
    lock = threading.Lock()

    class LauncherHandler(handler_for()):
        def send_json(self, data, code=200):
            self.send_data(code, "application/json; charset=utf-8",
                           json.dumps(data, ensure_ascii=False).encode())

        def do_GET(self):
            if self.headers.get("Host") != f"{HOST}:{PORT}":
                self.send_error(403)
                return
            path = urlsplit(self.path).path
            if path == "/api/overview":
                try:
                    self.send_json(read_overview())
                except (OSError, sqlite3.Error):
                    self.send_json({"error": "Журнал временно недоступен."}, 503)
            elif path == "/api/settings":
                try:
                    self.send_json(settings(config_path))
                except (OSError, ValueError, KeyError, TypeError):
                    self.send_json({"error": "Проверьте настройки счётчика."}, 503)
            elif path == "/help":
                content = (ROOT / "connection_guide.html").read_text(encoding="utf-8-sig")
                self.send_data(200, "text/html; charset=utf-8",
                               content.replace("dashboard_web/icon-192.png", "/icon-192.png").encode())
            elif path in PAGES:
                filename, mime = PAGES[path]
                self.send_data(200, mime, (ROOT / "dashboard_web" / filename).read_bytes())
            else:
                if path == "/stats":
                    self.path = "/"
                super().do_GET()

        def do_POST(self):
            if self.headers.get("Host") != f"{HOST}:{PORT}" or self.headers.get("Origin") != ORIGIN:
                self.send_error(403)
                return
            action = urlsplit(self.path).path
            if action == "/api/settings":
                try:
                    size = int(self.headers.get("Content-Length", 0))
                    if not 1 <= size <= 1024:
                        raise ValueError("Некорректный размер запроса.")
                    values = json.loads(self.rfile.read(size))
                    with lock:
                        save_settings(config_path, values)
                except (ValueError, KeyError, TypeError) as error:
                    self.send_json({"error": str(error)}, 400)
                    return
                self.send_json({"saved": True})
                return
            if action not in ACTIONS:
                self.send_error(404)
                return
            with lock:
                previous = processes.get(action)
                started = previous is None or previous.poll() is not None
                if started:
                    executable = Path(sys.executable)
                    if executable.name.lower() == "pythonw.exe":
                        executable = executable.with_name("python.exe")
                    args = [str(executable), "-B", ACTIONS[action]]
                    if action == "/start/wifi":
                        args.append("--wifi")
                    try:
                        processes[action] = spawn(args, cwd=ROOT, creationflags=subprocess.CREATE_NEW_CONSOLE)
                    except OSError:
                        self.send_error(500, "Could not launch")
                        return
            self.send_data(200, "application/json", json.dumps({"started": started}).encode())

    return LauncherHandler


class LauncherServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args()
    try:
        server = LauncherServer((HOST, PORT), launcher_handler())
    except OSError as error:
        # A second shortcut click should reuse the existing launcher.
        if error.errno not in (48, 98, 10048) and getattr(error, "winerror", None) != 10048:
            raise
        with socket.create_connection((HOST, PORT), timeout=2):
            pass
        if not options.no_browser:
            webbrowser.open(ORIGIN)
        return
    with server:
        print(ORIGIN, flush=True)
        if not options.no_browser:
            webbrowser.open(ORIGIN)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

