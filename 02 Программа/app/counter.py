import argparse
import json
from pathlib import Path
from time import monotonic

from camera_status import CameraStatus
from project_paths import SETTINGS
from line_counter import LineCounter
from stats import DATA, build_report, session


ROOT = Path(__file__).resolve().parent
WINDOW = "Grifon | Q or Esc to quit"


def live(config, camera_test=False, *, calibrating=False, video_test=False):
    import cv2

    anchor = config.get('anchor', 'bottom')
    if anchor not in ('center', 'bottom'):
        raise ValueError('anchor must be center or bottom')
    source = config["source"]
    if isinstance(source, str):
        source = str(ROOT / source)
    capture = cv2.VideoCapture(source)
    mirrored = config["line"].get("mirrored", False)

    def read_frame():
        ok, frame = capture.read()
        return ok, cv2.flip(frame, 1) if ok and mirrored else frame
    shown = False
    status = None
    try:
        if not capture.isOpened():
            raise RuntimeError(f"Cannot open source {source}. Check camera privacy and close other camera apps.")
        if isinstance(source, int):
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, config["width"])
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, config["height"])
        ok, frame = read_frame()
        if not ok:
            raise RuntimeError("Source opened but returned no frame")
        height, width = frame.shape[:2]
        if camera_test:
            print(f"Camera/source OK: {source}, {width}x{height}")
            return
        if calibrating:
            from calibrate_line import calibrate

            return calibrate(cv2, read_frame, frame, config, freeze=video_test)
        from ultralytics import YOLO

        points = [config["line"][key] for key in ("p1", "p2")]
        if any(len(point) != 2 or any(not 0 <= value <= 1 for value in point) for point in points):
            raise ValueError("Line coordinates must be normalized to [0, 1]")
        p1, p2 = [(round(x * (width - 1)), round(y * (height - 1))) for x, y in points]
        counter = LineCounter(p1, p2, config["line"]["inside_side"], config["dead_zone_px"],
                              config["min_hits"], config["max_gap_sec"], config["state_ttl_sec"])
        inside = config["initial_inside"]
        interval = config["snapshot_minutes"] * 60
        if inside < 0 or interval <= 0:
            raise ValueError("Invalid initial occupancy or snapshot interval")
        model_name = config["model"]
        bundled = ROOT / "models" / model_name
        model = YOLO(str(bundled) if bundled.is_file() else model_name)
        entered = exited = 0
        next_snapshot = monotonic() + interval
        fps = capture.get(cv2.CAP_PROP_FPS) if video_test else 0
        if video_test and not fps > 0:
            raise RuntimeError("Cannot determine video frame rate")
        frame_number = 0
        if video_test:
            next_snapshot = interval
        window = "Grifon | Test video | Q or Esc to quit" if video_test else WINDOW
        if isinstance(source, int) and not video_test:
            status = CameraStatus()
        with session(config["attraction"], DATA / "video-tests" if video_test else DATA) as record:
            record((entered, exited, max(0, inside)))
            try:
                while ok:
                    now = frame_number / fps if video_test else monotonic()
                    frame_number += 1
                    counter.expire(now)
                    result = model.track(frame, persist=True, tracker="bytetrack.yaml", classes=[0],
                                         conf=config["conf"], iou=config["iou"], imgsz=config["imgsz"],
                                         device="cpu", verbose=False)[0]
                    boxes = result.boxes
                    if boxes is not None and boxes.id is not None:
                        for track_id, bounds in zip(boxes.id.int().cpu().tolist(), boxes.xyxy.cpu().tolist()):
                            x1, y1, x2, y2 = map(int, bounds)
                            point = ((x1 + x2) // 2, y2 if anchor == "bottom" else (y1 + y2) // 2)
                            direction = counter.update(track_id, point, now)
                            if direction == "in":
                                entered += 1
                                inside += 1
                            elif direction == "out":
                                exited += 1
                                inside -= 1
                            if direction:
                                record((entered, exited, max(0, inside)), track_id, direction)
                            cv2.rectangle(frame, (x1, y1), (x2, y2), (80, 230, 80), 2)
                            cv2.circle(frame, point, 4, (80, 230, 80), -1)
                            cv2.putText(frame, f"ID {track_id}", (x1, max(18, y1 - 5)),
                                        cv2.FONT_HERSHEY_SIMPLEX, .6, (80, 230, 80), 2)
                    if status is not None:
                        status.publish(max(0, inside))
                    if now >= next_snapshot:
                        record((entered, exited, max(0, inside)))
                        next_snapshot = now + interval
                    cv2.line(frame, p1, p2, (0, 220, 255), 2)
                    middle = ((p1[0] + p2[0]) // 2, (p1[1] + p2[1]) // 2)
                    scale = 32 * counter.inside_side / counter.length
                    tip = (round(middle[0] - scale * counter.dy),
                           round(middle[1] + scale * counter.dx))
                    cv2.arrowedLine(frame, middle, tip, (0, 220, 255), 2, tipLength=.35)
                    cv2.putText(frame, f"In {entered}  Out {exited}  Inside {max(0, inside)}", (12, 28),
                                cv2.FONT_HERSHEY_SIMPLEX, .75, (0, 220, 255), 2)
                    cv2.imshow(window, frame)
                    shown = True
                    if cv2.waitKey(1) & 255 in (27, ord("q")) or cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                        break
                    ok, frame = read_frame()
                    if not ok and isinstance(source, int):
                        raise RuntimeError("Camera stopped supplying frames")
            finally:
                record((entered, exited, max(0, inside)))
    finally:
        if status is not None:
            status.close()
        capture.release()
        if shown:
            cv2.destroyAllWindows()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=SETTINGS / "config.json")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--camera-test", action="store_true")
    mode.add_argument("--report", action="store_true")
    mode.add_argument("--calibrate", action="store_true")
    mode.add_argument('--video', type=Path)
    args = parser.parse_args()
    try:
        if args.report:
            print(build_report())
        else:
            config = json.loads(args.config.read_text(encoding="utf-8-sig"))
            if args.video is not None:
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
    except (ImportError, OSError, RuntimeError, ValueError, KeyError) as error:
        print(f"Error: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
