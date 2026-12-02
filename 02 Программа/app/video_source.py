"""Source validation and bounded recovery. Network access is explicitly configured."""
from pathlib import Path
from urllib.parse import urlsplit


def resolve_source(value, root):
    if type(value) is int and value >= 0:
        return value, "camera"
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Select a camera number, video file or RTSP source")
    if "://" in value:
        try:
            parsed = urlsplit(value)
            if parsed.scheme.lower() not in ("rtsp", "rtsps") or not parsed.hostname:
                raise ValueError
            _ = parsed.port
        except ValueError:
            raise ValueError("Invalid RTSP source") from None
        return value, "network"
    return str(Path(root) / value), "file"


def open_capture(cv, source, kind, config):
    if kind == "network":
        cap = cv.VideoCapture(source, cv.CAP_FFMPEG, [
            cv.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000, cv.CAP_PROP_READ_TIMEOUT_MSEC, 2000,
        ])
    else:
        cap = cv.VideoCapture(source)
    if kind == "camera" and cap.isOpened():
        cap.set(cv.CAP_PROP_FRAME_WIDTH, config["width"])
        cap.set(cv.CAP_PROP_FRAME_HEIGHT, config["height"])
    return cap


def reconnect(opener, pause, *, attempts=3, read=None, stop=None):
    """Return an open capture and its first good frame. Release every failed attempt."""
    for attempt in range(attempts):
        if stop is not None and stop.is_set():
            break
        pause(0.25 * (attempt + 1))
        if stop is not None and stop.is_set():
            break
        candidate = None
        keep = False
        try:
            candidate = opener()
            if candidate.isOpened():
                ok, frame = candidate.read() if read is None else read(candidate)
                if ok and frame is not None:
                    keep = True
                    return candidate, frame
        except (OSError, RuntimeError):
            continue
        finally:
            if candidate is not None and not keep:
                candidate.release()
    return None, None



class LatestFrames:
    """Give a slow live consumer the newest decoded frame, never a backlog."""

    def __init__(self, capture, read):
        from threading import Condition, Thread

        self.condition = Condition()
        self.frame = None
        self.finished = False
        self.stop_requested = False
        self.dropped = 0
        self.worker = Thread(target=self._produce, args=(capture, read), daemon=True)
        self.worker.start()

    def _produce(self, capture, read):
        from time import perf_counter

        try:
            while True:
                with self.condition:
                    if self.stop_requested:
                        return
                ok, frame = read(capture)
                if not ok or frame is None:
                    return
                stamp = perf_counter()
                with self.condition:
                    if self.stop_requested:
                        return
                    if self.frame is not None:
                        self.dropped += 1
                    self.frame = (frame, stamp)
                    self.condition.notify()
        finally:
            try:
                capture.release()
            finally:
                with self.condition:
                    self.finished = True
                    self.condition.notify_all()

    def take(self, timeout=5.0):
        with self.condition:
            self.condition.wait_for(lambda: self.frame is not None or self.finished, timeout)
            frame, self.frame = self.frame, None
            return frame

    def close(self):
        with self.condition:
            self.stop_requested = True
            self.condition.notify_all()
        self.worker.join(timeout=3)
        return not self.worker.is_alive()
