import json
from pathlib import Path
from uuid import uuid4


WINDOW = "Grifon | Line calibration"


def choose_line(points, dead_zone):
    (x1, y1), (x2, y2), (x3, y3) = points
    dx, dy = x2 - x1, y2 - y1
    length = (dx * dx + dy * dy) ** 0.5
    if length < 10:
        raise ValueError("Place the endpoints farther apart.")
    distance = (dx * (y3 - y1) - dy * (x3 - x1)) / length
    if abs(distance) <= max(1, dead_zone):
        raise ValueError("Click farther from the line on the entrance side.")
    return 1 if distance > 0 else -1


def calibrate(cv2, read_frame, frame, config, *, freeze=False):
    clicks = []
    message = ""
    height, width = frame.shape[:2]

    def on_click(event, x, y, flags, param):
        nonlocal message
        if event == cv2.EVENT_LBUTTONDOWN and len(clicks) < 3 and 0 <= x < width and 0 <= y < height:
            clicks.append((x, y))
            message = ""

    cv2.namedWindow(WINDOW, cv2.WINDOW_AUTOSIZE)
    try:
        cv2.setMouseCallback(WINDOW, on_click)
        while True:
            preview = frame.copy()
            old = [tuple(round(v * limit) for v, limit in zip(config["line"][key], (width - 1, height - 1)))
                   for key in ("p1", "p2")]
            cv2.line(preview, *old, (150, 150, 150), 2)
            if len(clicks) >= 2:
                cv2.line(preview, clicks[0], clicks[1], (0, 220, 255), 3)
            for index, point in enumerate(clicks):
                color = (0, 220, 255) if index < 2 else (80, 230, 80)
                cv2.circle(preview, point, 6, color, -1)
            steps = ("Click the first endpoint", "Click the second endpoint",
                     "Click the entrance side", "Press Enter to save")
            for row, label in enumerate((message or steps[len(clicks)], "R: reset   Esc: cancel")):
                origin = (12, 30 + row * 28)
                cv2.putText(preview, label, origin, cv2.FONT_HERSHEY_SIMPLEX, .65, (0, 0, 0), 4)
                cv2.putText(preview, label, origin, cv2.FONT_HERSHEY_SIMPLEX, .65, (255, 255, 255), 1)
            cv2.imshow(WINDOW, preview)
            key = cv2.waitKey(1) & 255
            if key in (27, ord("q")) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                return
            if key == ord("r"):
                clicks.clear()
                message = ""
            if key in (10, 13) and len(clicks) == 3:
                try:
                    inside = choose_line(clicks, config["dead_zone_px"])
                except ValueError as error:
                    message = str(error)
                    clicks.clear()
                else:
                    return {
                        "p1": [clicks[0][0] / (width - 1), clicks[0][1] / (height - 1)],
                        "p2": [clicks[1][0] / (width - 1), clicks[1][1] / (height - 1)],
                        "inside_side": inside,
                    }
            if not freeze:
                ok, frame = read_frame()
                if not ok:
                    raise RuntimeError("Source stopped supplying frames during calibration")
    finally:
        cv2.destroyAllWindows()


def write_config(path, config):
    temporary = path.with_name(f".{path.name}-{uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
