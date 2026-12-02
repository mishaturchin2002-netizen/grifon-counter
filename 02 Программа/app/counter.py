import argparse
import csv
from contextlib import ExitStack
from dataclasses import replace
import json
import logging
import sqlite3
from math import isfinite
from statistics import median
from pathlib import Path
from time import sleep, perf_counter

from camera_status import CameraStatus
from count_region import CountingRegion
from event_store import backup_database, export_csv, open_session
from line_counter import LineCounter
from occupancy import Occupancy
from project_paths import SETTINGS
from stats import DATA, build_report
from trajectory import Observation, TrajectoryMemory
from vision_modes import torso_color
from video_source import LatestFrames, open_capture, reconnect, resolve_source

ROOT = Path(__file__).resolve().parent
LOG = logging.getLogger(__name__)
WINDOW = "Grifon vNext.3 | Q: close, C: correct occupancy"


def make_counter(config, width, height, *, crossing_allowed=None):
    line = config["line"]
    points = [line[key] for key in ("p1", "p2")]
    if any(len(point) != 2 or any(not 0 <= value <= 1 for value in point) for point in points):
        raise ValueError("Line coordinates must be normalized to [0, 1]")
    p1, p2 = [(round(x * (width - 1)), round(y * (height - 1))) for x, y in points]
    return LineCounter(p1, p2, line["inside_side"], config["dead_zone_px"],
                       config["min_hits"], config["max_gap_sec"], config["state_ttl_sec"], crossing_allowed=crossing_allowed)


def draw(cv, frame, counter, observations, bounds, occupancy, region=None, trails=None):
    if region is not None and (region.roi or region.exclusions):
        import numpy as np
        polygons = [(vertices, (110, 130, 255)) for vertices in region.exclusions]
        if region.roi:
            polygons.append((region.roi, (220, 182, 60)))
        for vertices, color in polygons:
            points = np.array([(round(x * (region.width - 1)), round(y * (region.height - 1)))
                               for x, y in vertices], dtype="int32")
            cv.polylines(frame, [points], True, color, 2)
    if trails:
        for points in trails.values():
            for first, second in zip(points, list(points)[1:]):
                cv.line(frame, first, second, (210, 145, 60), 2)
    for observation, (x1, y1, x2, y2) in zip(observations, bounds):
        cv.rectangle(frame, (x1, y1), (x2, y2), (80, 230, 80), 2)
        cv.circle(frame, observation.point, 4, (80, 230, 80), -1)
        cv.putText(frame, f"ID {observation.external_id}", (x1, max(18, y1 - 5)),
                   cv.FONT_HERSHEY_SIMPLEX, .55, (80, 230, 80), 2)
    p1 = counter.p1
    p2 = (p1[0] + counter.dx, p1[1] + counter.dy)
    middle = ((p1[0] + p2[0]) // 2, (p1[1] + p2[1]) // 2)
    scale = 32 * counter.inside_side / counter.length
    tip = (round(middle[0] - scale * counter.dy), round(middle[1] + scale * counter.dx))
    cv.line(frame, p1, p2, (0, 220, 255), 2)
    cv.arrowedLine(frame, middle, tip, (0, 220, 255), 2, tipLength=.35)
    label = occupancy.estimated if occupancy.estimated is not None else "?"
    cv.putText(frame, f"In {occupancy.entered}  Out {occupancy.exited}  Inside {label}",
               (12, 28), cv.FONT_HERSHEY_SIMPLEX, .75, (0, 220, 255), 2)


def live(config, camera_test=False, *, calibrating=False, video_test=False, headless=False, trace_path=None,
         frame_sink=None, state_sink=None, stop=None, take_correction=None, demonstration=False):
    import cv2

    source, kind = resolve_source(config["source"], ROOT)
    if (video_test or demonstration) and kind != "file":
        raise ValueError("Video test requires a file")
    anchor = config.get("anchor", "bottom")
    if state_sink:
        state_sink("Подключаем источник")
    if anchor not in ("center", "bottom"):
        raise ValueError("anchor must be center or bottom")
    def opener():
        try:
            return open_capture(cv2, source, kind, config)
        except cv2.error:
            raise RuntimeError("Could not initialize the video source") from None

    def read(cap):
        try:
            return cap.read()
        except cv2.error:
            return False, None

    capture = opener()
    mirrored = config["line"].get("mirrored", False)

    def flip(frame):
        return cv2.flip(frame, 1) if mirrored else frame

    shown = False
    status = None
    stream_buffer = None
    try:
        if not capture.isOpened():
            raise RuntimeError("Cannot open selected video source")
        ok, frame = read(capture)
        if not ok or frame is None:
            raise RuntimeError("Source opened but returned no frame")
        height, width = frame.shape[:2]
        if camera_test:
            print(f"Source OK: {kind}, {width}x{height}", flush=True)
            return
        if calibrating:
            from calibrate_line import calibrate

            def read_frame():
                good, next_frame = read(capture)
                return good, flip(next_frame) if good and next_frame is not None else next_frame

            return calibrate(cv2, read_frame, flip(frame), config, freeze=video_test)

        from ultralytics import YOLO

        configured_model = config["model"]
        bundled = ROOT / "models" / configured_model
        if not bundled.exists():
            raise ValueError("Model not found. Install the weights in app/models or adjust the profile.")
        weights = str(bundled)
        use_recovery = config.get("trajectory_recovery", False)
        interval = config["snapshot_minutes"] * 60
        if not isfinite(interval) or interval <= 0:
            raise ValueError("Invalid snapshot interval")
        initial = config.get("initial_inside")
        capacity = config.get("capacity")
        if capacity is not None and (type(capacity) is not int or capacity < 1):
            raise ValueError("Capacity must be a positive integer")
        occupancy = Occupancy(initial)
        is_file = kind == "file"
        fps = capture.get(cv2.CAP_PROP_FPS) if is_file else 0
        expected_frames = capture.get(cv2.CAP_PROP_FRAME_COUNT) if is_file else 0
        if is_file and (not isfinite(fps) or fps <= 0):
            raise RuntimeError("Cannot determine video frame rate")

        def fresh_tracking():
            return (YOLO(weights), make_counter(config, width, height, crossing_allowed=region.allows_crossing),
                    TrajectoryMemory(recovery_gap=min(.6, config["max_gap_sec"]),
                                     ttl=config["state_ttl_sec"], require_appearance=True) if use_recovery else None)

        dest = DATA / "video-tests" if video_test or is_file else DATA
        if demonstration:
            dest = DATA / "demo"
        if not is_file:
            status = CameraStatus(place=config["attraction"], capacity=capacity)
        use_latest = not is_file and config.get("latest_frames", False)
        captured_at = perf_counter()
        dropped_frames = 0
        if use_latest:
            stream_buffer = LatestFrames(capture, read)
            capture = None
        region = CountingRegion(config.get("count_region", {}), width, height)
        with ExitStack() as stack:
            trace = None
            if trace_path is not None:
                stream = stack.enter_context(trace_path.open("x", encoding="utf-8", newline=""))
                trace = csv.writer(stream)
                trace.writerow(["frame", "time_s", "id", "anchor_x", "anchor_y", "x1", "y1", "x2", "y2",
                                "width", "height", "rejection", "event"])
            journal = stack.enter_context(open_session(dest, config["attraction"], initial, capacity=capacity))
            journal.record(occupancy, video_seconds=0 if is_file else None)
            model, counter, memory = fresh_tracking()
            next_snapshot = interval if is_file else perf_counter() + interval
            frame_number = 0
            track_epoch = 0
            restored_ids = 0
            model_seconds = 0.0
            from collections import defaultdict, deque
            model_latencies = deque(maxlen=20000)
            total_latencies = deque(maxlen=20000)
            trails = defaultdict(lambda: deque(maxlen=16))
            last_preview = 0.0
            video_seconds = 0 if is_file else None
            started = perf_counter()
            while not (stop and stop.is_set()):
                if frame.shape[:2] != (height, width):
                    journal.diagnostic("resolution_changed")
                    raise RuntimeError("Source resolution changed. Check calibration before restarting.")
                frame = flip(frame)
                now = frame_number / fps if is_file else (captured_at if use_latest else perf_counter())
                video_seconds = now if is_file else None
                frame_number += 1
                counter.expire(now)
                model_started = perf_counter()
                try:
                    boxes = model.track(frame, persist=True, tracker=config.get("tracker", "bytetrack.yaml"), classes=[0],
                                        conf=config["conf"], iou=config["iou"], imgsz=config["imgsz"], rect=config.get("rect", True),
                                        device="cpu", verbose=False)[0].boxes
                except (ValueError, RuntimeError, OSError):
                    journal.diagnostic("tracking_failed")
                    raise
                elapsed = perf_counter() - model_started
                model_seconds += elapsed
                if headless:
                    model_latencies.append(elapsed)
                observations, bounds_for_display = [], []
                if boxes is not None and boxes.id is not None:
                    for raw, bounds in zip(boxes.id.int().cpu().tolist(), boxes.xyxy.cpu().tolist()):
                        x1, y1, x2, y2 = map(int, bounds)
                        if x2 <= x1 or y2 <= y1:
                            continue
                        point = ((x1 + x2) // 2, y2 if anchor == "bottom" else (y1 + y2) // 2)
                        bounds = (x1, y1, x2, y2)
                        color = torso_color(cv2, frame, bounds) if memory else None
                        observations.append(Observation(raw, point, x2 - x1, y2 - y1, color))
                        bounds_for_display.append(bounds)
                mapping = memory.update(observations, now) if memory else None
                for observation, bounds in zip(observations, bounds_for_display):
                    raw = observation.external_id
                    identifier = mapping[raw] if mapping is not None else raw
                    rejection = region.rejection(observation.point, bounds)
                    if rejection:
                        counter.tracks.pop(identifier, None)
                    direction = None if rejection else counter.update(identifier, observation.point, now)
                    if trace is not None:
                        trace.writerow([frame_number, video_seconds, raw, *observation.point, *bounds,
                                        width, height, rejection, direction])
                    if direction:
                        previous_deficit = occupancy.deficit_seen
                        occupancy.record(direction)
                        journal.record(occupancy, track=track_epoch * 1_000_000_000 + identifier, direction=direction,
                                       video_seconds=video_seconds)
                        if not previous_deficit and occupancy.deficit_seen:
                            journal.diagnostic("negative_balance")
                if take_correction is not None and (correction := take_correction()) is not None:
                    occupancy = journal.correct(occupancy, *correction, video_seconds=video_seconds)
                if status is not None:
                    status.publish(occupancy.estimated)
                if now >= next_snapshot:
                    journal.record(occupancy, video_seconds=video_seconds)
                    next_snapshot = now + interval
                if frame_sink is not None:
                    visible = {ob.external_id for ob in observations}
                    for track in tuple(trails):
                        if track not in visible:
                            del trails[track]
                    for ob in observations:
                        trails[ob.external_id].append(ob.point)
                    if perf_counter() - last_preview >= .08:
                        last_preview = perf_counter()
                        draw(cv2, frame, counter, observations, bounds_for_display, occupancy, region, trails)
                        display_width = min(width, 900)
                        preview = cv2.resize(frame, (display_width, max(1, round(height * display_width / width))))
                        frame_sink(preview, dict(incoming=occupancy.entered, outgoing=occupancy.exited,
                                                 inside=occupancy.estimated, capacity=capacity,
                                                 fps=frame_number / max(perf_counter() - started, .001),
                                                 session=journal.id))
                if headless:
                    total_latencies.append(perf_counter() - captured_at)
                if not headless:
                    draw(cv2, frame, counter, observations, bounds_for_display, occupancy)
                    cv2.imshow(WINDOW, frame)
                    shown = True
                    key = cv2.waitKey(1) & 255
                    if key in (27, ord("q")) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                        break
                    if key in (ord("c"), ord("C")) and not is_file:
                        from operator_correction import ask

                        journal.record(replace(occupancy, interrupted=True))
                        status.publish(None, state="adjusting", force=True)
                        correction = ask(lambda: status.publish(None, state="adjusting", force=True))
                        counter.tracks.clear()
                        if correction is not None:
                            occupancy = journal.correct(occupancy, *correction)
                        else:
                            # People could cross while the operator dialog was open.
                            occupancy.interrupted = True
                            journal.record(occupancy)
                        status.publish(occupancy.estimated, force=True)

                if stream_buffer is not None:
                    item = stream_buffer.take()
                    ok = item is not None
                    if ok:
                        frame, captured_at = item
                else:
                    ok, frame = read(capture)
                    captured_at = perf_counter()
                if ok and frame is not None:
                    continue
                if is_file:
                    if isfinite(expected_frames) and frame_number + 2 < expected_frames:
                        journal.diagnostic("video_truncated")
                        raise RuntimeError("Video decoding stopped early. Try a complete or re-encoded file.")
                    break
                if stop and stop.is_set():
                    break
                if state_sink:
                    state_sink("Поток прерван. Переподключаемся")
                journal.diagnostic("source_lost")
                occupancy.interrupted = True
                journal.record(occupancy)
                def wait_before_retry(delay):
                    status.publish(None, state="reconnecting", force=True)
                    sleep(delay)

                if stream_buffer is not None:
                    if not stream_buffer.close():
                        journal.diagnostic("recovery_failed")
                        raise RuntimeError("Video driver did not respond. Restart the camera before retrying.")
                    dropped_frames += stream_buffer.dropped
                    stream_buffer = None
                else:
                    capture.release()
                capture, frame = reconnect(opener, wait_before_retry, read=read, stop=stop)
                if capture is None:
                    if stop and stop.is_set():
                        break
                    journal.diagnostic("recovery_failed")
                    raise RuntimeError("Video stopped. Reconnect the source and start a new session.")
                if frame.shape[:2] != (height, width):
                    journal.diagnostic("resolution_changed")
                    raise RuntimeError("Source resolution changed. Recalibrate before restarting.")
                if use_latest:
                    captured_at = perf_counter()
                    stream_buffer = LatestFrames(capture, read)
                    capture = None
                if state_sink:
                    state_sink("Поток восстановлен. Загрузку нужно сверить")
                journal.diagnostic("source_restored")
                trails.clear()
                track_epoch += 1
                restored_ids += memory.restored if memory is not None else 0
                model, counter, memory = fresh_tracking()

            journal.record(occupancy, video_seconds=video_seconds)
            result = {"session": journal.id, "frames": frame_number, "entered": occupancy.entered, "exited": occupancy.exited,
                      "dropped_frames": dropped_frames + (stream_buffer.dropped if stream_buffer is not None else 0),
                      "restored_ids": restored_ids + (memory.restored if memory is not None else 0),
                      "inside": occupancy.estimated, "raw_inside": occupancy.raw,
                      "model_ms_per_frame": round(1000 * model_seconds / max(1, frame_number), 2),
                      "processing_fps": round(frame_number / max(perf_counter() - started, 1e-6), 2)}
            if headless and frame_number:
                ordered = sorted(model_latencies)
                result["model_p95_ms"] = round(1000 * ordered[int(.95 * (len(ordered) - 1))], 2)
                ordered = sorted(total_latencies)
                result["frame_median_ms"] = round(1000 * median(ordered), 2)
                result["frame_p95_ms"] = round(1000 * ordered[int(.95 * (len(ordered) - 1))], 2)
            if headless and frame_sink is None:
                print(json.dumps(result), flush=True)
            return result
    finally:
        if status is not None:
            status.close()
        if stream_buffer is not None:
            stream_buffer.close()
        if capture is not None:
            capture.release()
        if shown:
            cv2.destroyAllWindows()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=SETTINGS / "config.json")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--initial-inside", type=int, help="Manual starting count for this run")
    parser.add_argument("--trace", type=Path, help="Write tracked coordinates from the test file to a new CSV")
    parser.add_argument("--imgsz", type=int, choices=(320, 416, 512, 640), help="YOLO input size for this run")
    parser.add_argument("--recover-ids", action=argparse.BooleanOptionalAction, default=None,
                        help="Enable or disable experimental short-gap trajectory matching")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--camera-test", action="store_true")
    mode.add_argument("--report", action="store_true")
    mode.add_argument("--export-csv", action="store_true")
    mode.add_argument("--backup", type=Path, metavar="SQLITE_FILE")
    mode.add_argument("--calibrate", action="store_true")
    mode.add_argument("--video", type=Path)
    args = parser.parse_args()
    if args.trace and not args.headless:
        parser.error("--trace requires --headless")
    if args.headless and args.video is None:
        parser.error("--headless requires --video")
    try:
        if args.backup is not None:
            backup_database(DATA, args.backup)
        elif args.report or args.export_csv:
            export_csv(DATA)
            export_csv(DATA / "video-tests")
            if args.report:
                print(build_report())
        else:
            config = json.loads(args.config.read_text(encoding="utf-8-sig"))
            if not isinstance(config, dict):
                raise ValueError("Configuration must contain a JSON object")
            if args.initial_inside is not None:
                Occupancy(args.initial_inside)
                config["initial_inside"] = args.initial_inside
            if args.imgsz is not None:
                config["imgsz"] = args.imgsz
            if args.recover_ids is not None:
                config["trajectory_recovery"] = args.recover_ids
            if args.headless:
                live(dict(config, source=str(args.video.resolve())), video_test=True, headless=True, trace_path=args.trace)
            elif args.video is not None:
                from profile_launcher import play_test_video
                play_test_video(config, args.video, live)
            elif args.camera_test:
                live(config, camera_test=True)
            elif args.calibrate:
                from calibrate_line import write_config
                line = live(config, calibrating=True)
                if line is not None:
                    config["line"] = dict(line, mirrored=config["line"].get("mirrored", False))
                    write_config(args.config, config)
            else:
                from profile_launcher import launch
                launch(config, args.config, live)
    except KeyboardInterrupt:
        return 130
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError, sqlite3.Error) as error:
        print(f"Error: {error}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
