"""Measure the one-frame buffer using generated timestamps, without a camera."""
import json
from time import perf_counter, sleep

from video_source import LatestFrames


def main():
    class Source:
        frame = 0
        released = False
        started = perf_counter()

        def read(self):
            if self.frame == 60:
                return False, None
            sleep(max(0, self.started + self.frame / 30 - perf_counter()))
            self.frame += 1
            return True, self.frame

        def release(self):
            self.released = True

    cap = Source()
    stream = LatestFrames(cap, lambda source: source.read())
    ages = []
    ids = []
    try:
        while packet := stream.take(timeout=1):
            frame, stamp = packet
            ages.append((perf_counter() - stamp) * 1000)
            ids.append(frame)
            sleep(.1)
    finally:
        stream.close()
    assert ids == sorted(set(ids))
    assert len(ids) + stream.dropped == cap.frame and cap.released
    print(json.dumps(dict(produced=cap.frame, consumed=len(ids), dropped=stream.dropped,
                          newest_consumed=ids[-1], maximum_buffer_age_ms=round(max(ages), 2),
                          source_fps=30, consumer_sleep_s=.1), indent=2))


if __name__ == "__main__":
    main()
