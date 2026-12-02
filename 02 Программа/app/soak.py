"""Repeat and close a file session in the same process, recording RSS and journal integrity."""
import argparse
import gc
import json
import sqlite3
from contextlib import redirect_stdout
from pathlib import Path
from time import monotonic

import psutil

import counter
from event_store import DB_NAME, read_records
from project_paths import SETTINGS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("journal_dir", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--seconds", type=int, default=180)
    args = parser.parse_args()
    if not 30 <= args.seconds <= 3600:
        parser.error("--seconds must be between 30 and 3600")
    if args.journal_dir.exists():
        parser.error("Select a fresh test journal directory")
    counter.DATA = args.journal_dir.resolve()
    config = json.loads((SETTINGS / "config.json").read_text(encoding="utf-8-sig"))
    config.update(source=str(args.video.resolve()), initial_inside=0, imgsz=320, rect=False, model="yolov8n.onnx")
    proc = psutil.Process()
    started = monotonic()
    runs = []
    with open(args.report.with_suffix(".log"), "w", encoding="utf-8") as stdout:
        while monotonic() - started < args.seconds:
            with redirect_stdout(stdout):
                result = counter.live(config, headless=True)
            gc.collect()
            result["rss_after_session_mib"] = round(proc.memory_info().rss / 2**20, 1)
            runs.append(result)
            args.report.write_text(json.dumps(dict(elapsed_s=round(monotonic()-started,2), runs=runs), indent=2),
                                   encoding="utf-8")
    folder = counter.DATA / "video-tests"
    known, rows = read_records(folder)
    with sqlite3.connect(folder / DB_NAME) as database:
        integrity = database.execute("PRAGMA integrity_check").fetchone()[0]
    assert len(known) == len(runs)
    assert sum(bool(row["direction"]) for row in rows) == sum(r["entered"] + r["exited"] for r in runs)
    assert integrity == "ok"
    args.report.write_text(json.dumps(dict(elapsed_s=round(monotonic()-started,2), sessions=len(known),
                                           integrity=integrity, runs=runs), indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
