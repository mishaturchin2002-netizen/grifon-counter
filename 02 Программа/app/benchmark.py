"""Replay identical full videos sequentially and record CPU, memory and event accuracy."""
import argparse
import csv
import hashlib
import json
import platform
from importlib.metadata import PackageNotFoundError
import subprocess
import sys
import tempfile
import time
from importlib.metadata import version
from pathlib import Path

import psutil

from evaluate import compare
from event_store import read_records
from project_paths import DATA, SETTINGS


def sample_run(command):
    started = time.perf_counter()
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as log:
        child = subprocess.Popen(command, stdout=log, stderr=log, text=True)
        samples = []
        process = psutil.Process(child.pid)
        workers = {}
        try:
            while child.poll() is None:
                time.sleep(.25)
                if child.poll() is not None:
                    break
                try:
                    running = process.children(recursive=True) or [process]
                    current = [workers.setdefault(worker.pid, worker) for worker in running]
                    samples.append((sum(worker.cpu_percent() for worker in current),
                                    sum(worker.memory_info().rss for worker in current)))
                except psutil.NoSuchProcess:
                    break
            if child.wait() != 0:
                log.seek(0)
                raise RuntimeError(log.read()[-2500:])
            log.seek(0)
            result = json.loads(log.read().splitlines()[-1])
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=10)
        result.update(wall_s=round(time.perf_counter() - started, 2),
                      process_cpu_pct=round(sum(item[0] for item in samples) / max(1, len(samples))
                                            / (psutil.cpu_count() or 1), 1),
                      peak_sampled_rss_mib=round(max((item[1] for item in samples), default=0) / 2**20, 1))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("annotations", type=Path)
    parser.add_argument("matrix", type=Path, help="JSON list of named configuration overrides")
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeat", type=int, default=2)
    args = parser.parse_args()
    with args.annotations.open(encoding="utf-8-sig", newline="") as labels:
        expected = [(row["direction"], float(row["time_s"])) for row in csv.DictReader(labels)]
    base = json.loads((SETTINGS / "config.json").read_text(encoding="utf-8-sig"))
    matrix = json.loads(args.matrix.read_text(encoding="utf-8-sig"))
    with args.video.open("rb") as clip:
        digest = hashlib.file_digest(clip, "sha256").hexdigest()
    versions = {}
    for package in ("ultralytics", "torch", "opencv-python", "onnxruntime", "openvino"):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            continue
    result = dict(build="vNext.3", platform=platform.platform(), processor=platform.processor(),
                  versions=versions,
                  video_sha256=digest, tolerance_s=1,
                  metrics_scope="whole video", cpu_sampling="process tree, normalized by logical cores", runs=[])
    script = Path(__file__).with_name("counter.py")
    with tempfile.TemporaryDirectory() as temp:
        config = Path(temp) / "config.json"
        for repeat in range(1, args.repeat + 1):
            for entry in matrix if repeat % 2 else reversed(matrix):
                cfg = dict(base, **entry["config"])
                cfg["initial_inside"] = 0
                for key in ("model", "tracker"):
                    file = entry.get(key + "_file")
                    if file:
                        cfg[key] = str((args.matrix.parent / file).resolve())
                config.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
                run = sample_run([sys.executable, "-B", str(script), "--config", str(config),
                                  "--video", str(args.video.resolve()), "--headless"])
                _, records = read_records(DATA / "video-tests", only=run["session"])
                events = [(r["direction"], r["video_seconds"]) for r in records if r["direction"]]
                run.update(name=entry["name"], repeat=repeat,
                           config=entry, accuracy=compare(expected, events, 1))
                result["runs"].append(run)
                args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
                print(entry["name"], repeat, run["processing_fps"], run["entered"], run["exited"], flush=True)


if __name__ == "__main__":
    main()
