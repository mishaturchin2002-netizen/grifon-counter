"""Offline manual event labeling by frame. Only video files are accepted."""
import argparse
import csv
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
from PIL import Image, ImageTk


class Labeler:
    def __init__(self, root, video):
        self.root = root
        self.capture = cv2.VideoCapture(str(video))
        self.rate = self.capture.get(cv2.CAP_PROP_FPS)
        self.count = int(self.capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if not self.capture.isOpened() or self.rate <= 0 or self.count < 1:
            self.capture.release()
            raise ValueError("Не удалось открыть выбранный видеофайл.")
        self.frame = 0
        self.valid = False
        self.changed = False
        self.events = []
        root.title("Грифон · ручная разметка")
        self.preview = ttk.Label(root, anchor="center")
        self.preview.grid(row=0, column=0, columnspan=2, sticky="nsew")
        self.frame_label = ttk.Label(root)
        self.frame_label.grid(row=1, column=0, columnspan=2)
        self.slider = ttk.Scale(root, from_=0, to=self.count - 1, command=self.seek)
        self.slider.grid(row=2, column=0, columnspan=2, sticky="ew", padx=10)
        bar = ttk.Frame(root)
        bar.grid(row=3, column=0, columnspan=2, sticky="ew", padx=8, pady=5)
        for text, command in (("← Кадр", lambda: self.step(-1)), ("Кадр →", lambda: self.step(1)),
                              ("Вход (I)", lambda: self.mark("in")), ("Выход (O)", lambda: self.mark("out")),
                              ("Убрать последнюю", self.remove), ("Сохранить CSV…", self.save)):
            ttk.Button(bar, text=text, command=command).pack(side="left", padx=3)
        self.marks = tk.Listbox(root, height=5)
        self.marks.grid(row=4, column=0, columnspan=2, sticky="ew", padx=10)
        ttk.Label(root, text="Для двух одновременных проходов поставьте две отметки.").grid(row=5, column=0, columnspan=2)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        for key, fn in (("<Left>", lambda: self.step(-1)), ("<Right>", lambda: self.step(1)),
                        ("<i>", lambda: self.mark("in")), ("<o>", lambda: self.mark("out"))):
            root.bind(key, lambda _event, callback=fn: callback())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.seek(0)

    def seek(self, value):
        self.frame = min(self.count - 1, max(0, int(round(float(value)))))
        self.capture.set(cv2.CAP_PROP_POS_FRAMES, self.frame)
        self.valid, frame = self.capture.read()
        if not self.valid:
            self.frame_label.configure(text="Кадр не прочитан")
            return
        image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        image.thumbnail((900, 520))
        self.picture = ImageTk.PhotoImage(image)
        self.preview.configure(image=self.picture)
        self.frame_label.configure(text=f"Кадр {self.frame + 1} из {self.count} · {self.frame / self.rate:.3f} с")

    def step(self, direction):
        target = min(self.count - 1, max(0, self.frame + direction))
        self.slider.set(target)
        if self.frame != target:
            self.seek(target)

    def mark(self, direction):
        if self.valid:
            self.events.append((self.frame, direction))
            self.marks.insert("end", f"{self.frame / self.rate:.3f} с · " + ("Вход" if direction == "in" else "Выход"))
            self.changed = True

    def remove(self):
        if self.events:
            self.events.pop()
            self.marks.delete("end")
            self.changed = True

    def save(self):
        destination = filedialog.asksaveasfilename(parent=self.root, defaultextension=".csv",
                                                    title="Ручная разметка", filetypes=[("CSV", "*.csv")])
        if not destination:
            return
        try:
            with open(destination, "w", newline="", encoding="utf-8-sig") as output:
                writer = csv.writer(output)
                writer.writerow(("time_s", "direction"))
                writer.writerows((f"{frame / self.rate:.3f}", direction) for frame, direction in sorted(self.events))
            self.changed = False
        except OSError as error:
            messagebox.showerror("Разметка", str(error), parent=self.root)

    def close(self):
        if self.changed and not messagebox.askyesno("Разметка", "Закрыть без сохранения?", parent=self.root):
            return
        self.capture.release()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("video", nargs="?", type=Path)
    args = parser.parse_args()
    root = tk.Tk()
    root.withdraw()
    path = args.video or Path(filedialog.askopenfilename(parent=root, title="Выберите видеофайл"))
    try:
        if not path.is_file():
            root.destroy()
            return 0
        Labeler(root, path.resolve())
    except ValueError as error:
        messagebox.showerror("Разметка", str(error), parent=root)
        root.destroy()
        return 1
    root.deiconify()
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
