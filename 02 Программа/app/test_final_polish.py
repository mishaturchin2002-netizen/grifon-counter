import csv
import io
import sqlite3
import tempfile
import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import counter
from count_region import CountingRegion
from dashboard import dashboard, filtered_csv, occupancy_period
from event_store import DB_NAME, backup_database, open_session, restore_database
from line_counter import LineCounter
from occupancy import Occupancy
from operator_app import normalized_point
from study_tracking import probe


class IdentityTests(unittest.TestCase):
    def test_color_gate_does_not_claim_identical_trajectories_are_resolved(self):
        baseline = {case["case"]: case["matched"] for case in probe(False)}
        stricter = {case["case"]: case["matched"] for case in probe(True)}
        self.assertTrue(stricter["short_gap"])
        self.assertTrue(baseline["different_color_same_path"])
        self.assertFalse(stricter["different_color_same_path"])
        self.assertTrue(stricter["same_color_same_path"])
        self.assertFalse(stricter["ambiguous_overlap"])
        self.assertFalse(stricter["clipped_camera_box"])


class GeometryTests(unittest.TestCase):
    def test_jump_over_exclusion_never_becomes_a_crossing(self):
        exclusion = [[.45,.45],[.55,.45],[.55,.55],[.45,.55]]
        region = CountingRegion({"exclude": [exclusion]}, 101, 101)
        counter = LineCounter((0,50),(100,50),1,2,2,2,5, crossing_allowed=region.allows_crossing)
        for index, y in enumerate((30, 30, 70, 70)):
            self.assertIsNone(counter.update(1,(50,y),index*.1))
        for index, y in enumerate((30, 30, 70, 70)):
            crossing = counter.update(2,(70,y),index*.1)
        self.assertEqual(crossing, "in")

    def test_mouse_points_outside_letterbox_are_ignored(self):
        rectangle = (40, 60, 101, 51)
        self.assertIsNone(normalized_point(rectangle, 39, 60))
        self.assertIsNone(normalized_point(rectangle, 120, 111))
        self.assertEqual(normalized_point(rectangle, 40, 60), (0., 0.))
        self.assertEqual(normalized_point(rectangle, 90, 85), (.5, .5))


class ReportsTests(unittest.TestCase):
    def test_over_capacity_time_and_unknown_after_loss(self):
        zero = datetime(2026, 12, 2, 10)
        values = ((0, 4), (20, 6), (50, None), (90, 2), (120, 0))
        rows = [dict(time=zero + timedelta(seconds=t), session="S", inside=n, capacity=5)
                for t, n in values]
        result = occupancy_period(rows, zero + timedelta(seconds=10), zero + timedelta(seconds=110))
        self.assertEqual(result["peak_time"], zero + timedelta(seconds=20))
        self.assertEqual(result["above_capacity_s"], 30)
        self.assertEqual(result["occupancy_known_seconds"], 60)
        self.assertEqual(result["average"], 4.33)

    def test_restore_isolated_copy_and_export_exact_filtered_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            working = folder / "work"
            a = Occupancy(0)
            with open_session(working, "=Example", 0, capacity=2) as journal:
                a.record("in")
                journal.record(a, track=1, direction="in")
            with open_session(working, "Other", 3, capacity=4) as journal:
                a = Occupancy(3)
                a.record("out")
                journal.record(a, track=2, direction="out")
            snap = folder / "backup.sqlite3"
            backup_database(working, snap)
            copy = folder / "restored"
            self.assertEqual(restore_database(snap, copy), copy / DB_NAME)
            before = (working / DB_NAME).read_bytes()
            with self.assertRaises(FileExistsError):
                restore_database(snap, working)
            self.assertEqual((working / DB_NAME).read_bytes(), before)
            filtered = dashboard({"place":"=Example"}, copy)
            self.assertEqual(filtered["incoming"], 1)
            self.assertEqual(filtered["outgoing"], 0)
            csv_rows = list(csv.DictReader(io.StringIO(filtered_csv(filtered).decode("utf-8-sig"))))
            self.assertEqual([(x["direction"], x["attraction"]) for x in csv_rows], [("in", "'=Example")])
            self.assertEqual(dashboard({"mode":"test"}, copy)["incoming"], 0)

    def test_non_grifon_database_is_rejected_before_creation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bogus = root / "bad.sqlite3"
            db = sqlite3.connect(bogus)
            db.execute("CREATE TABLE sample(id INTEGER)")
            db.close()
            with self.assertRaises(ValueError):
                restore_database(bogus, root / "target")
            self.assertFalse((root / "target").exists())

    def test_stop_flushes_one_frame_and_marks_session_completed(self):
        stop = Event()
        frame = SimpleNamespace(shape=(100, 100))
        released = []

        class Capture:
            def isOpened(self):
                return True

            def read(self):
                return True, frame

            def get(self, setting):
                return 30 if setting == 5 else 300

            def release(self):
                released.append(True)

        class Model:
            def __init__(self, _model):
                pass

            def track(self, _frame, **_options):
                stop.set()
                return [SimpleNamespace(boxes=None)]

        config = dict(source="input.mp4", width=100, height=100, model="yolov8n.pt", anchor="center",
                      line=dict(p1=[0,.5], p2=[1,.5], inside_side=1), max_gap_sec=2, state_ttl_sec=5,
                      dead_zone_px=2, min_hits=2, initial_inside=0, snapshot_minutes=5, attraction="Stop",
                      imgsz=320, conf=.1, iou=.5)
        cv = SimpleNamespace(error=OSError, CAP_PROP_FPS=5, CAP_PROP_FRAME_COUNT=7)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "models").mkdir()
            (root / "models/yolov8n.pt").touch()
            with (patch.dict(sys.modules, {"cv2": cv, "ultralytics": SimpleNamespace(YOLO=Model)}),
                  patch.object(counter, "ROOT", root),
                  patch.object(counter, "open_capture", return_value=Capture()),
                  patch.object(counter, "DATA", root)):
                result = counter.live(config, headless=True, stop=stop, demonstration=True)
            self.assertEqual(result["frames"], 1)
            self.assertEqual(released, [True])
            db = sqlite3.connect(root / "demo" / DB_NAME)
            try:
                self.assertEqual(db.execute("SELECT outcome FROM sessions").fetchone(), ("completed",))
            finally:
                db.close()
            self.assertTrue(next((root / "demo").glob("*/events.csv")).exists())
