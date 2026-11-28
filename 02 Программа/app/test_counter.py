import csv
import tempfile
import unittest
from pathlib import Path

from line_counter import LineCounter
from stats import build_report, session


class LineTests(unittest.TestCase):
    def setUp(self):
        self.counter = LineCounter((10, 50), (90, 50), 1, 2, 2, 2, 5)

    def feed(self, points, x=50):
        return [self.counter.update(1, (x, y), i / 10) for i, y in enumerate(points)]

    def test_in_and_out(self):
        self.assertEqual(self.feed([40, 40, 49, 55, 56, 60, 40, 39]),
                         [None, None, None, None, "in", None, None, "out"])

    def test_crossing_beyond_endpoint(self):
        self.assertEqual(self.feed([40, 40, 60, 60], x=95), [None] * 4)

    def test_jitter_and_single_detection(self):
        self.assertEqual(self.feed([40, 40, 49, 51, 55, 51, 40]), [None] * 7)

    def test_gap_resets_side(self):
        self.feed([40, 40])
        self.assertIsNone(self.counter.update(1, (50, 60), 3))
        self.assertIsNone(self.counter.update(1, (50, 60), 3.1))
        self.counter.expire(9)
        self.assertFalse(self.counter.tracks)

    def test_new_id_does_not_inherit_side(self):
        self.feed([40, 40])
        self.assertIsNone(self.counter.update(2, (50, 60), .2))
        self.assertIsNone(self.counter.update(2, (50, 60), .3))


class StatsTests(unittest.TestCase):
    def test_csv_and_report(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with session("Скалодром <1>", root) as record:
                record((0, 0, 0))
                record((1, 0, 1), 4, "in")
                record((1, 1, 0), 4, "out")
            with next(root.glob("*/events.csv")).open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual([(r["track_id"], r["direction"], r["inside"]) for r in rows],
                             [("4", "in", "1"), ("4", "out", "0")])
            report = build_report(root).read_text(encoding="utf-8")
            self.assertIn("Скалодром &lt;1&gt; — 1", report)
            self.assertEqual(report.count("value='1'"), 2)

    def test_empty_report(self):
        with tempfile.TemporaryDirectory() as temp:
            report = build_report(Path(temp)).read_text(encoding="utf-8")
            self.assertIn("Проходов пока нет", report)
