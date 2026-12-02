import json
from pathlib import Path
import webbrowser
import tkinter as tk
from tkinter import filedialog, simpledialog, ttk


ROOT = Path(__file__).resolve().parent


def orient_line(line, mirrored):
    if mirrored == line.get("mirrored", False):
        return line
    return dict(line, p1=[1 - line["p1"][0], line["p1"][1]],
                p2=[1 - line["p2"][0], line["p2"][1]],
                inside_side=-line["inside_side"], mirrored=mirrored)


def choose_profile(profiles, initial_counts):
    root = tk.Tk()
    root.title("Грифон — место подсчёта")
    root.resizable(False, False)
    root.iconbitmap(default=str(ROOT / "park-icon.ico"))
    header = tk.Frame(root, background="#18342f", padx=20, pady=13)
    header.grid(row=0, column=0, sticky="ew")
    badge = tk.PhotoImage(file=str(ROOT / "dashboard_web" / "icon-192.png")).subsample(5)
    tk.Label(header, image=badge, background="#18342f").pack(side="left", padx=(0, 8))
    tk.Label(header, text="Грифон", foreground="white", background="#18342f",
             font=("Segoe UI", 18, "bold")).pack(side="left")
    frame = ttk.Frame(root, padding=20)
    frame.grid(row=1, column=0, sticky="nsew")
    ttk.Label(frame, text="Место подсчёта").grid(row=0, column=0, columnspan=3, sticky="w")
    names = list(profiles)
    selection = ttk.Combobox(frame, values=names, state="readonly", width=38)
    selection.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6, 16))
    selection.current(0)
    mirrored = tk.BooleanVar()
    inside_text = tk.StringVar()

    def update_mirror(_event=None):
        name = selection.get()
        mirrored.set(profiles[name].get("mirrored", False))
        value = initial_counts[name]
        inside_text.set("" if value is None else str(value))

    selection.bind("<<ComboboxSelected>>", update_mirror)
    update_mirror()
    ttk.Checkbutton(frame, text="Отразить по горизонтали", variable=mirrored).grid(
        row=2, column=0, columnspan=3, sticky="w", pady=(0, 12))
    ttk.Label(frame, text="Уже внутри (пусто, если неизвестно)").grid(
        row=3, column=0, columnspan=2, sticky="w", pady=(0, 8))
    ttk.Entry(frame, textvariable=inside_text, width=10).grid(row=3, column=2, sticky="ew", pady=(0, 8))
    result = None

    def finish(action, name):
        nonlocal result
        initial = None
        value = inside_text.get().strip()
        if action != "video" and value:
            try:
                initial = int(value)
                if initial < 0:
                    raise ValueError
            except ValueError:
                status.set("Введите целое число от 0 или оставьте поле пустым.")
                return
        result = action, name, mirrored.get(), initial
        root.destroy()

    def create():
        while True:
            name = simpledialog.askstring("Новая калибровка", "Название места", parent=root)
            if name is None:
                return
            name = name.strip()
            if name and name not in profiles:
                finish("new", name)
                return
            status.set("Введите новое непустое название.")

    def select_video():
        folder = Path.home() / "Pictures" / "Camera Roll"
        filename = filedialog.askopenfilename(
            parent=root, title="Выберите тестовое видео",
            initialdir=str(folder) if folder.is_dir() else str(Path.home()),
            filetypes=[("Видео", "*.mp4 *.avi *.mov *.mkv *.webm"), ("Все файлы", "*.*")])
        if filename:
            finish("video", filename)

    status = tk.StringVar()
    ttk.Button(frame, text="Начать подсчёт",
               command=lambda: finish("start", selection.get())).grid(row=4, column=0, padx=(0, 6))
    ttk.Button(frame, text="Изменить линию",
               command=lambda: finish("edit", selection.get())).grid(row=4, column=1, padx=(0, 6))
    ttk.Button(frame, text="Создать калибровку", command=create).grid(row=4, column=2)
    ttk.Label(frame, textvariable=status).grid(row=5, column=0, columnspan=3, sticky="w")
    ttk.Button(frame, text="Проверить видео", command=select_video).grid(
        row=6, column=0, columnspan=2, sticky="w", pady=(12, 0))
    ttk.Button(frame, text="Подключение",
               command=lambda: webbrowser.open((ROOT / "connection_guide.html").as_uri())).grid(
                   row=6, column=2, sticky="e", pady=(12, 0))
    root.mainloop()
    return result


def launch(config, config_path, live):
    from calibrate_line import write_config

    path = config_path.with_name(f"{config_path.stem}.profiles.json")
    default_name = config["attraction"]
    profiles = {default_name: config["line"]}
    if path.exists():
        profiles.update(json.loads(path.read_text(encoding="utf-8-sig")))
    place_settings = config.get("place_settings", {})
    while True:
        initial_counts = {name: place_settings.get(name, {}).get("initial_inside", config.get("initial_inside"))
                          for name in profiles}
        choice = choose_profile(profiles, initial_counts)
        if choice is None:
            return
        action, name, mirrored, initial = choice
        if action == "video":
            if play_test_video(config, Path(name), live, mirrored=mirrored):
                return
            continue
        previous = profiles.get(name, config["line"])
        line = orient_line(previous, mirrored)
        overrides = place_settings.get(name, {})
        allowed = ("source", "width", "height", "initial_inside", "capacity", "anchor", "count_region", "latest_frames")
        selected = dict(config, **{key: overrides[key] for key in allowed if key in overrides})
        selected.update(attraction=name, line=line)
        if action != "start":
            calibrated = live(selected, False, calibrating=True)
            if calibrated is None:
                continue
            selected["line"] = line = dict(calibrated, mirrored=mirrored)
        if line != previous or action == "new":
            profiles[name] = line
            write_config(path, profiles)
        selected["initial_inside"] = initial
        live(selected, False)
        return


def play_test_video(config, path, live, *, mirrored=None):
    from stats import DATA, build_report

    if mirrored is None:
        mirrored = config["line"].get("mirrored", False)
    selected = dict(config, source=str(path.resolve()), attraction=path.name,
                    line=orient_line(config["line"], mirrored))
    line = live(selected, calibrating=True, video_test=True)
    if line is None:
        return False
    selected["line"] = dict(line, mirrored=mirrored)
    live(selected, video_test=True)
    report = build_report(DATA / "video-tests")
    print(f"Video test report: {report}")
    webbrowser.open(report.as_uri())
    return True