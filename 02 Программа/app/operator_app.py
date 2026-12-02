"""Desktop controls for the existing GRIFON pipeline."""
import argparse
import json
import queue
import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from copy import deepcopy
from http.server import ThreadingHTTPServer
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from urllib.parse import urlencode

from calibrate_line import choose_line, write_config
from count_region import CountingRegion
from counter import ROOT, live
from dashboard import handler_for
from event_store import backup_database, restore_database
from project_paths import DATA, SETTINGS
from video_source import open_capture, resolve_source
from vision_modes import DEFAULT_MODE, configure, options

BG = "#101923"
PANEL = "#192936"
FIELD = "#233747"
TEXT = "#eef6fb"
MUTED = "#a6bac9"
BLUE = "#75d0ed"
GOLD = "#f2ca69"
TITLE = "GRIFON Counter · vNext.3"

CONFIG = SETTINGS / "config.json"
OPERATOR_PROFILES = SETTINGS / "operator-profiles.json"
SOURCE_TYPES = ("Камера USB", "Видеофайл", "RTSP")


def load_json(path, default):
    if not path.exists():
        return default
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} должен содержать объект JSON")
    return data


def normalized_point(canvas_rect, x, y):
    left, top, width, height = canvas_rect
    if width < 2 or height < 2 or not (left <= x < left + width and top <= y < top + height):
        return None
    return ((x - left) / (width - 1), (y - top) / (height - 1))


class Operator:
    def __init__(self, root, video=None):
        self.root = root
        self.base = load_json(CONFIG, {})
        lines = load_json(CONFIG.with_suffix(".profiles.json"), {})
        self.line_profiles = {self.base["attraction"]: self.base["line"], **lines}
        self.profiles = load_json(OPERATOR_PROFILES, {})
        self.frame = None
        self.frame_rect = None
        self.frame_is_overlay = False
        self.photo = None
        self.polygons = {}
        self.clicks = []
        self.tool = None
        self.stop = threading.Event()
        self.worker = None
        self.frames = queue.Queue(maxsize=1)
        self.events = queue.SimpleQueue()
        self.corrections = queue.Queue(maxsize=1)
        self.closed = False
        self.scope = "work"
        self.current_session = None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(data=DATA))
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self.stats_url = f"http://127.0.0.1:{self.server.server_port}"
        self.fields = {}
        self.readouts = {}
        self.controls = []
        self.make_widgets()
        self.select_profile()
        if video:
            self.fields["kind"].set(SOURCE_TYPES[1])
            self.fields["source"].set(str(video))
            self.fields["demo"].set(True)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(50, self.poll)

    def make_widgets(self):
        root = self.root
        root.title(TITLE)
        root.configure(background=BG)
        root.minsize(900, 650)
        root.geometry("1220x820")
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background=PANEL, foreground=TEXT)
        style.configure("TButton", padding=(9, 5), background=FIELD, foreground=TEXT)
        style.map("TButton", background=[("active", "#345975"), ("disabled", PANEL)],
                  foreground=[("disabled", MUTED)])
        style.configure("Primary.TButton", background="#217a9c", foreground="white")
        style.configure("TEntry", fieldbackground="#ecf5fb", foreground="#122633", padding=4)
        style.configure("TCombobox", fieldbackground="#ecf5fb", foreground="#122633", padding=4)
        style.map("TCombobox", fieldbackground=[("readonly", "#ecf5fb")], foreground=[("readonly", "#122633")])
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=PANEL, padding=(18, 7))
        style.map("TNotebook.Tab", background=[("selected", FIELD)])

        header = tk.Frame(root, bg=BG, padx=18, pady=12)
        header.pack(fill="x")
        logo_path = ROOT / "dashboard_web/icon-192.png"
        self.logo = tk.PhotoImage(file=logo_path).subsample(5)
        tk.Label(header, image=self.logo, bg=BG).pack(side="left", padx=(0, 9))
        tk.Label(header, text="GRIFON Counter", font=("Segoe UI", 21, "bold"), bg=BG, fg=TEXT).pack(side="left")
        self.status = tk.StringVar(value="Источник ожидает выбора")
        tk.Label(header, textvariable=self.status, bg=BG, fg=BLUE, wraplength=520, justify="right").pack(side="right")
        body = tk.Frame(root, bg=BG, padx=16)
        body.pack(fill="both", expand=True)
        side = ttk.Notebook(body)
        side.pack(side="left", fill="y", padx=(0, 12))
        basic, technical = ttk.Frame(side, padding=11), ttk.Frame(side, padding=11)
        side.add(basic, text="Сеанс")
        side.add(technical, text="Настройки")

        place = self.field(basic, "place", "Аттракцион", 0, tuple(self.line_profiles) + tuple(self.profiles))
        place.configure(state="normal")
        place.bind("<<ComboboxSelected>>", self.select_profile)
        self.field(basic, "kind", "Источник", 2, SOURCE_TYPES)
        source = self.field(basic, "source", "Номер, путь или адрес RTSP", 4)
        self.source_widget = source
        self.fields["kind"].trace_add("write", self.source_mode)
        self.action(basic, 6, "Выбрать видео…", self.pick_file)
        self.field(basic, "mode", "Вычислительный режим", 7, options())
        self.field(basic, "initial", "Людей внутри на старте", 9)
        self.field(basic, "capacity", "Вместимость", 11)
        self.fields["demo"] = tk.BooleanVar()
        demo = ttk.Checkbutton(basic, text="Демонстрационный сеанс", variable=self.fields["demo"])
        demo.grid(row=13, column=0, sticky="w", pady=(0, 6))
        self.controls.append((demo, "normal"))
        self.action(basic, 14, "Предпросмотр для калибровки", self.preview)
        self.action(basic, 15, "Запустить подсчёт", self.start, "Primary.TButton")
        self.stop_button = self.action(basic, 16, "Остановить", self.stop_count, busy=True)
        self.correct_button = self.action(basic, 17, "Сверить загрузку…", self.correct, busy=True)

        self.field(technical, "dead_zone", "Полоса нечувствительности, пикс.", 0)
        self.field(technical, "anchor", "Опорная точка", 2, ("Центр рамки", "Низ рамки"))
        self.field(technical, "max_height", "Предел высоты рамки, %", 4)
        self.field(technical, "max_width", "Предел ширины рамки, %", 6)
        for row, name, text in ((8, "roi_enabled", "Применять область ROI"), (9, "exclude_enabled", "Применять исключения")):
            self.fields[name] = tk.BooleanVar()
            check = ttk.Checkbutton(technical, text=text, variable=self.fields[name])
            check.grid(row=row, column=0, sticky="w", pady=3)
            self.controls.append((check, "normal"))
        self.action(technical, 10, "Сохранить профиль", self.save_profile)
        self.action(technical, 11, "Копия рабочего журнала…", self.backup)
        self.action(technical, 12, "Восстановить копию…", self.restore)

        space = tk.Frame(body, bg=BG)
        space.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(space, bg="#15232d", highlightthickness=0, height=330)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _evt: self.paint())
        self.canvas.bind("<Button-1>", self.preview_click)
        tools = tk.Frame(space, bg=BG, pady=8)
        tools.pack(fill="x")
        for text, fn in (
            ("Линия", lambda: self.mark("line")), ("ROI", lambda: self.mark("roi")),
            ("Исключение", lambda: self.mark("exclude")), ("Готово", self.commit_mark),
            ("Убрать зоны", self.clear_zones),
        ):
            button = ttk.Button(tools, text=text, command=fn)
            button.pack(side="left", padx=(0, 4))
            self.controls.append((button, "normal"))
        self.hint = tk.StringVar(value="Для настройки линии откройте кадр через «Предпросмотр».")
        tk.Label(space, textvariable=self.hint, bg=BG, fg=MUTED, anchor="w", justify="left",
                 wraplength=620, pady=3).pack(fill="x")
        row = tk.Frame(space, bg=BG)
        row.pack(fill="x", pady=(3, 8))
        for key, label in (("incoming", "Входы"), ("outgoing", "Выходы"),
                           ("inside", "Оценка внутри"), ("fps", "Обработка")):
            item = tk.Frame(row, bg=PANEL, padx=9, pady=6)
            item.pack(side="left", fill="both", expand=True, padx=(0, 5))
            tk.Label(item, text=label, fg=MUTED, bg=PANEL).pack(anchor="w")
            var = self.readouts[key] = tk.StringVar(value="—")
            tk.Label(item, textvariable=var, font=("Segoe UI", 15, "bold"), fg=TEXT, bg=PANEL).pack(anchor="w")
        footer = tk.Frame(space, bg=BG, pady=4)
        footer.pack(fill="x")
        ttk.Button(footer, text="Панель и диагностика", command=self.dashboard).pack(side="left")
        ttk.Button(footer, text="Скачать Excel", command=self.excel).pack(side="left", padx=6)
        self.set_busy(False)

    def field(self, box, key, label, row, choices=None):
        ttk.Label(box, text=label).grid(row=row, column=0, sticky="w")
        value = self.fields[key] = tk.StringVar()
        state = "readonly" if choices is not None and key != "place" else "normal"
        if choices is None:
            widget = ttk.Entry(box, textvariable=value, width=26)
        else:
            widget = ttk.Combobox(box, textvariable=value, values=tuple(dict.fromkeys(choices)), width=24, state=state)
        widget.grid(row=row + 1, column=0, sticky="ew", pady=(2, 7))
        self.controls.append((widget, state))
        return widget

    def action(self, parent, row, label, command, style="TButton", busy=False):
        button = ttk.Button(parent, text=label, command=command, style=style)
        button.grid(row=row, column=0, sticky="ew", pady=(2, 3))
        if not busy:
            self.controls.append((button, "normal"))
        return button

    def source_mode(self, *_args):
        self.source_widget.configure(show="•" if self.fields["kind"].get() == "RTSP" else "")

    def select_profile(self, _event=None):
        name = self.fields["place"].get() or self.base["attraction"]
        stored = self.profiles.get(name, {})
        base = {**self.base, **stored}
        self.line = base.get("line") if "line" in stored else self.line_profiles.get(name, self.base["line"])
        self.polygons = deepcopy(base.get("count_region", {}))
        kind = stored.get("source_kind", SOURCE_TYPES[0])
        self.fields["place"].set(name)
        self.fields["kind"].set(kind)
        self.fields["source"].set(str(stored.get("source", self.base["source"] if kind == SOURCE_TYPES[0] else "")))
        for key, value in (
            ("mode", stored.get("vision_mode", DEFAULT_MODE)),
            ("initial", base.get("initial_inside")), ("capacity", base.get("capacity")),
            ("anchor", "Центр рамки" if base.get("anchor") == "center" else "Низ рамки"),
            ("dead_zone", base["dead_zone_px"]),
            ("roi_enabled", bool(self.polygons.get("roi"))), ("exclude_enabled", bool(self.polygons.get("exclude"))),
            ("max_height", int(self.polygons.get("max_box_height", 1) * 100)),
            ("max_width", int(self.polygons.get("max_box_width", 1) * 100)),
        ):
            self.fields[key].set(value if value is not None else "")
        self.fields["demo"].set(False)
        self.tool = None
        self.clicks.clear()
        self.frame = None
        self.paint()

    def pick_file(self):
        name = filedialog.askopenfilename(parent=self.root, title="Выберите видео",
                                          filetypes=[("Видео", "*.mp4 *.avi *.mov *.mkv *.webm"), ("Все файлы", "*.*")])
        if name:
            self.fields["kind"].set(SOURCE_TYPES[1])
            self.fields["source"].set(name)

    def source_config(self):
        kind, value = self.fields["kind"].get(), self.fields["source"].get().strip()
        if kind == SOURCE_TYPES[0]:
            if not value.isdecimal():
                raise ValueError("Укажите номер камеры, например 0.")
            return int(value)
        if not value:
            raise ValueError("Выберите файл или введите адрес RTSP.")
        resolved, resolved_kind = resolve_source(value, ROOT)
        expected = "file" if kind == SOURCE_TYPES[1] else "network"
        if resolved_kind != expected:
            raise ValueError("Указанный источник не соответствует выбранному типу.")
        if resolved_kind == "file" and not Path(resolved).is_file():
            raise ValueError("Файл видео не найден.")
        return resolved

    def config(self):
        name = self.fields["place"].get().strip()
        if not name:
            raise ValueError("Введите название аттракциона.")
        def integer(key, title, minimum, maximum, optional=False):
            value = self.fields[key].get().strip()
            if optional and not value:
                return None
            if not value.isdecimal() or not minimum <= int(value) <= maximum:
                raise ValueError(f"{title} — целое число от {minimum} до {maximum}.")
            return int(value)
        region = {
            "max_box_height": integer("max_height", "Высота рамки", 1, 100) / 100,
            "max_box_width": integer("max_width", "Ширина рамки", 1, 100) / 100,
        }
        if self.fields["roi_enabled"].get() and self.polygons.get("roi"):
            region["roi"] = self.polygons["roi"]
        if self.fields["exclude_enabled"].get() and self.polygons.get("exclude"):
            region["exclude"] = self.polygons["exclude"]
        CountingRegion(region, 1920, 1080)
        cfg = dict(self.base, attraction=name, source=self.source_config(), line=self.line, count_region=region,
                   initial_inside=integer("initial", "Начальная загрузка", 0, 1000000, True),
                   capacity=integer("capacity", "Вместимость", 1, 1000000, True),
                   anchor="center" if self.fields["anchor"].get() == "Центр рамки" else "bottom",
                   dead_zone_px=integer("dead_zone", "Полоса нечувствительности", 0, 200))
        return configure(cfg, self.fields["mode"].get())

    def save_profile(self):
        try:
            settings = self.config()
            fields = ("line", "count_region", "initial_inside", "capacity", "anchor", "dead_zone_px")
            profile = {key: settings[key] for key in fields}
            profile["vision_mode"] = self.fields["mode"].get()
            profile["source_kind"] = self.fields["kind"].get()
            source = settings["source"]
            if type(source) is int:
                profile["source"] = source
            # Local filenames and RTSP addresses (which may contain passwords) stay out of saved profiles.
            self.profiles[settings["attraction"]] = profile
            SETTINGS.mkdir(parents=True, exist_ok=True)
            write_config(OPERATOR_PROFILES, self.profiles)
            self.status.set("Профиль сохранён")
        except (OSError, ValueError, TypeError) as error:
            self.status.set(str(error))

    def set_busy(self, busy, counting=False):
        for widget, state in self.controls:
            widget.configure(state="disabled" if busy else state)
        self.stop_button.configure(state="normal" if busy else "disabled")
        self.correct_button.configure(state="normal" if counting else "disabled")

    def start_worker(self, target, *, counting=False):
        if self.worker is not None:
            return
        self.stop.clear()
        self.set_busy(True, counting=counting)
        self.worker = threading.Thread(target=target, daemon=True)
        self.worker.start()

    def preview(self):
        try:
            source, kind = resolve_source(self.source_config(), ROOT)
        except ValueError as error:
            self.status.set(str(error))
            return
        self.status.set("Загружаем кадр")
        mirrored = self.line.get("mirrored", False)
        def worker():
            import cv2
            try:
                cap = open_capture(cv2, source, kind, self.base)
                try:
                    ok, frame = cap.read() if cap.isOpened() else (False, None)
                    if not ok or frame is None:
                        raise RuntimeError("Источник не выдал кадр.")
                    self.put_frame(cv2.flip(frame, 1) if mirrored else frame, None)
                finally:
                    cap.release()
                self.events.put(("done", "Предпросмотр готов"))
            except Exception:
                self.events.put(("done", "Источник недоступен. Проверьте выбранный файл или подключение."))
        self.start_worker(worker)

    def start(self):
        try:
            cfg = self.config()
            _, kind = resolve_source(cfg["source"], ROOT)
            demo = self.fields["demo"].get()
            if demo and kind != "file":
                raise ValueError("Для демонстрации выберите видеофайл.")
            if kind != "file":
                if not messagebox.askyesno("Видеопоток", "Подключить выбранную камеру и начать рабочий сеанс?",
                                           parent=self.root):
                    return
        except (ValueError, TypeError) as error:
            self.status.set(str(error))
            return
        self.tool = None
        self.clicks.clear()
        self.scope = "demo" if demo else ("test" if kind == "file" else "work")
        self.hint.set({"demo": "Демонстрация · отдельный журнал",
                       "test": "Видеотест · отдельный журнал",
                       "work": "Рабочий сеанс"}[self.scope])
        self.current_session = None
        self.status.set("Запускаем обработку")
        for var in self.readouts.values():
            var.set("—")
        def worker():
            try:
                result = live(cfg, headless=True, frame_sink=self.put_frame, stop=self.stop,
                              state_sink=lambda msg: self.events.put(("status", msg)),
                              take_correction=self.next_correction, demonstration=demo)
                self.events.put(("done", f"Сеанс сохранён · {result['entered']} входов, {result['exited']} выходов"))
            except Exception as error:
                message = str(error).splitlines()[0] if str(error) else type(error).__name__
                if kind == "network":
                    message = "Ошибка RTSP. Проверьте подключение, профиль и доступность движка."
                self.events.put(("done", message))
        self.start_worker(worker, counting=True)

    def put_frame(self, frame, telemetry):
        try:
            self.frames.get_nowait()
        except queue.Empty:
            pass
        self.frames.put_nowait((frame, telemetry))

    def next_correction(self):
        try:
            return self.corrections.get_nowait()
        except queue.Empty:
            return None

    def correct(self):
        reason = simpledialog.askstring("Сверка загрузки", "Причина (до 200 символов)", parent=self.root)
        if reason is None:
            return
        if not 1 <= len(reason.strip()) <= 200:
            self.status.set("Укажите причину длиной от 1 до 200 символов")
            return
        count = simpledialog.askinteger("Сверка загрузки", "Сколько человек сейчас внутри?",
                                        minvalue=0, maxvalue=1000000, parent=self.root)
        if count is None:
            return
        if self.worker is None:
            self.status.set("Сеанс уже завершён")
            return
        try:
            self.corrections.put_nowait((count, reason.strip()))
            self.status.set("Сверка будет записана с ближайшим обработанным кадром")
        except queue.Full:
            self.status.set("Предыдущая корректировка ещё ожидает применения")

    def poll(self):
        try:
            frame, data = self.frames.get_nowait()
        except queue.Empty:
            pass
        else:
            self.frame = frame
            self.frame_is_overlay = data is not None
            self.paint()
            if data is not None:
                self.current_session = data["session"]
                inside = data["inside"]
                capacity = data["capacity"]
                self.readouts["incoming"].set(data["incoming"])
                self.readouts["outgoing"].set(data["outgoing"])
                self.readouts["inside"].set("Неизвестно" if inside is None else (
                    f"{inside} / {capacity} · {inside / capacity:.0%}" if capacity else str(inside)))
                self.readouts["fps"].set(f'{data["fps"]:.1f} кадр/с')
                self.status.set("Вместимость превышена" if capacity and inside is not None and inside > capacity
                                else "Обработка идёт")
        while True:
            try:
                event, text = self.events.get_nowait()
            except queue.Empty:
                break
            self.status.set(text)
            if event == "done":
                self.worker = None
                self.next_correction()
                self.set_busy(False)
        if self.closed and self.worker is None:
            self.server.shutdown()
            self.server.server_close()
            self.root.destroy()
        else:
            self.root.after(50, self.poll)

    def paint(self):
        canvas = self.canvas
        canvas.delete("all")
        if self.frame is None:
            self.frame_rect = None
            canvas.create_text(canvas.winfo_width() // 2, canvas.winfo_height() // 2,
                               text="Откройте видео или выберите камеру", fill=MUTED, font=("Segoe UI", 13))
            return
        from PIL import Image, ImageTk
        h, w = self.frame.shape[:2]
        ratio = min(canvas.winfo_width() / w, canvas.winfo_height() / h)
        width, height = max(1, round(w * ratio)), max(1, round(h * ratio))
        left, top = (canvas.winfo_width() - width) // 2, (canvas.winfo_height() - height) // 2
        self.frame_rect = (left, top, width, height)
        self.photo = ImageTk.PhotoImage(Image.fromarray(self.frame[:, :, ::-1]).resize((width, height)))
        canvas.create_image(left, top, anchor="nw", image=self.photo)

        def point(p):
            return left + p[0] * (width - 1), top + p[1] * (height - 1)

        if self.worker is None and not self.frame_is_overlay:
            line = [point(self.line[key]) for key in ("p1", "p2")]
            (ax, ay), (bx, by) = line
            dx, dy = bx - ax, by - ay
            length = (dx**2 + dy**2)**.5
            if length:
                nx, ny = -dy / length, dx / length
                side = self.line["inside_side"]
                midx, midy = (ax + bx) / 2, (ay + by) / 2
                band = float(self.fields["dead_zone"].get() or 0) * ratio if self.fields["dead_zone"].get().isdigit() else 0
                if band:
                    for sign in (-1, 1):
                        ox, oy = nx * band * sign, ny * band * sign
                        canvas.create_line(ax + ox, ay + oy, bx + ox, by + oy, fill=GOLD, dash=(3, 4))
                canvas.create_line(midx, midy, midx + nx * 28 * side, midy + ny * 28 * side, fill=GOLD, arrow="last", width=2)
            canvas.create_line(*line, fill=GOLD, width=3)
            shapes = []
            if self.fields["roi_enabled"].get() and self.polygons.get("roi"):
                shapes.append((self.polygons["roi"], BLUE))
            if self.fields["exclude_enabled"].get():
                shapes.extend((polygon, "#ff9e91") for polygon in self.polygons.get("exclude", []))
            for polygon, color in shapes:
                canvas.create_polygon([point(p) for p in polygon], outline=color, fill="", width=2, dash=(6, 4))
        for p in self.clicks:
            x, y = point(p)
            canvas.create_oval(x-4, y-4, x+4, y+4, fill=BLUE, outline="")
        if len(self.clicks) > 1:
            canvas.create_line([point(p) for p in self.clicks], fill=BLUE, width=2)

    def mark(self, tool):
        if self.frame is None or self.frame_is_overlay or self.worker is not None:
            self.status.set("Сначала откройте кадр предпросмотра.")
            return
        self.tool = tool
        self.clicks.clear()
        self.hint.set("Две точки линии, затем сторона входа." if tool == "line"
                      else "Укажите вершины по контуру и нажмите «Готово».")
        self.paint()

    def preview_click(self, event):
        if self.tool and self.frame_rect:
            point = normalized_point(self.frame_rect, event.x, event.y)
            if point and len(self.clicks) < 40:
                self.clicks.append(point)
                if self.tool == "line" and len(self.clicks) == 3:
                    self.commit_mark()
                else:
                    self.paint()

    def commit_mark(self):
        if self.tool is None:
            return
        try:
            if self.tool == "line":
                if len(self.clicks) != 3:
                    raise ValueError("Для линии нужны три точки.")
                h, w = self.frame.shape[:2]
                points = [(x * (w - 1), y * (h - 1)) for x, y in self.clicks]
                side = choose_line(points, int(self.fields["dead_zone"].get()))
                self.line = dict(self.line, p1=self.clicks[0], p2=self.clicks[1], inside_side=side)
            else:
                from count_region import polygon
                shape = polygon([list(point) for point in self.clicks])
                if self.tool == "roi":
                    self.polygons["roi"] = shape
                    self.fields["roi_enabled"].set(True)
                else:
                    self.polygons.setdefault("exclude", []).append(shape)
                    self.fields["exclude_enabled"].set(True)
            self.clicks.clear()
            self.tool = None
            self.hint.set("Калибровка готова. Сохраните профиль, чтобы использовать её повторно.")
        except ValueError as error:
            self.hint.set(str(error) + " Выберите инструмент снова для сброса точек.")
        self.paint()

    def clear_zones(self):
        self.polygons.pop("roi", None)
        self.polygons.pop("exclude", None)
        self.clicks.clear()
        self.tool = None
        self.paint()

    def report_query(self):
        filters = {"mode": self.scope}
        if self.current_session:
            filters["session"] = self.current_session
        return urlencode(filters)

    def dashboard(self):
        webbrowser.open(self.stats_url + "/?" + self.report_query())

    def excel(self):
        webbrowser.open(self.stats_url + "/api/excel?" + self.report_query())

    def backup(self):
        target = filedialog.asksaveasfilename(parent=self.root, defaultextension=".sqlite3",
                                              title="Копия рабочего журнала", initialfile="grifon-backup.sqlite3")
        if target:
            self.maintenance(lambda: backup_database(DATA, target), "Рабочий журнал скопирован")

    def restore(self):
        source = filedialog.askopenfilename(parent=self.root, title="Выберите резервную копию",
                                            filetypes=[("SQLite", "*.sqlite3 *.db"), ("Все файлы", "*.*")])
        if not source:
            return
        folder = filedialog.askdirectory(parent=self.root, title="Куда положить восстановленную копию")
        if folder:
            target = Path(folder) / datetime.now().strftime("Грифон восстановлен %Y-%m-%d %H-%M-%S")
            self.maintenance(lambda: restore_database(source, target), f"Копия восстановлена в {target.name}")

    def maintenance(self, action, success):
        def worker():
            try:
                action()
                self.events.put(("status", success))
            except Exception as error:
                self.events.put(("status", str(error)))
        threading.Thread(target=worker, daemon=True).start()

    def stop_count(self):
        self.stop.set()
        self.status.set("Завершаем обработку и записываем сеанс")

    def close(self):
        self.closed = True
        self.stop_count()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo-video", type=Path)
    args = parser.parse_args()
    root = tk.Tk()
    try:
        Operator(root, args.demo_video)
    except (OSError, ValueError, KeyError, TypeError) as error:
        root.withdraw()
        messagebox.showerror("Грифон", f"Проверьте настройки профиля. {error}", parent=root)
        root.destroy()
        return 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
