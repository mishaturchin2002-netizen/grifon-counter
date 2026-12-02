import csv
import io
import zipfile
from xml.etree import ElementTree
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from count_region import CountingRegion
from dashboard import dashboard, mean_occupancy, workbook
from event_store import DB_NAME, backup_database, open_session, read_records
from occupancy import Occupancy
from video_source import LatestFrames


class RegionTests(unittest.TestCase):
    def test_inclusion_exclusion_and_box_size(self):
        region = CountingRegion({"roi": [[.2,.2],[.8,.2],[.8,.8],[.2,.8]],
                                "exclude": [[[.4,.4],[.6,.4],[.6,.6],[.4,.6]]],
                                "max_box_height": .8}, 101, 101)
        self.assertIsNone(region.rejection((20, 50), (0, 5, 30, 70)))
        self.assertEqual(region.rejection((15, 50), (0, 5, 30, 70)), "outside_roi")
        self.assertEqual(region.rejection((50, 50), (20, 5, 80, 70)), "excluded_zone")
        self.assertEqual(region.rejection((75, 50), (20, 0, 95, 100)), "box_too_large")
        self.assertIsNone(CountingRegion({}, 101, 101).rejection((50, 50), (0, 0, 101, 101)))


class LiveBufferTests(unittest.TestCase):
    def test_slow_consumer_receives_one_latest_frame_and_handle_released_once(self):
        class Capture:
            released = 0

            def release(self):
                self.released += 1

        cap = Capture()
        sequence = iter(range(25))
        buffer = LatestFrames(cap, lambda _: (True, next(sequence, None)))
        buffer.worker.join(timeout=1)
        self.assertEqual(buffer.take(timeout=.1)[0], 24)
        self.assertEqual(buffer.dropped, 24)
        self.assertIsNone(buffer.take(timeout=.1))
        self.assertTrue(buffer.close())
        self.assertEqual(cap.released, 1)


class CorrectionAndDataTests(unittest.TestCase):
    def test_adjustment_after_loss_is_atomic_and_does_not_change_passages(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            value = Occupancy(None)
            with open_session(root, "Test", None) as journal:
                value.record("out")
                journal.record(value, track=2, direction="out")
                with self.assertRaises(ValueError):
                    journal.correct(value, 4, " ")
                corrected = journal.correct(value, 4, "Ручной пересчёт")
                self.assertIsNone(value.estimated)
                self.assertEqual((corrected.entered, corrected.exited, corrected.estimated), (0, 1, 4))
                corrected.record("in")
                journal.record(corrected, track=2, direction="in")
                self.assertEqual(corrected.estimated, 5)
            _, _, adjustments = read_records(root, include_corrections=True)
            self.assertEqual((adjustments[0]["previous"], adjustments[0]["corrected"]), (None, 4))
            result = dashboard({}, root)
            self.assertEqual((result["incoming"], result["outgoing"], result["peak"]), (1, 1, 5))
            self.assertEqual(result["corrections"][0]["reason"], "Ручной пересчёт")

    def test_average_weights_intervals_and_skips_unknown(self):
        start = datetime(2026, 1, 1)
        rows = [dict(session="one", time=start + timedelta(seconds=delta), inside=value)
                for delta, value in ((0, 2), (10, None), (20, 6), (50, 0))]
        self.assertEqual(mean_occupancy(rows, start, None), (6, 5, 40))
        self.assertEqual(mean_occupancy(rows, start + timedelta(seconds=5), start + timedelta(seconds=25)), (6, 4, 10))

    def test_loaded_database_and_csv_excel_remain_consistent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            value = Occupancy(0)
            count = 1500
            inserted = threading.Event()
            observed = []
            with open_session(root, "Test", 0) as journal:
                def read_concurrently():
                    inserted.wait(timeout=3)
                    _, rows = read_records(root)
                    observed.append(len(rows))

                reader = threading.Thread(target=read_concurrently)
                reader.start()
                for i in range(count):
                    value.record("in")
                    journal.record(value, track=i, direction="in")
                    if i == 49:
                        inserted.set()
                reader.join(timeout=3)
            self.assertGreaterEqual(observed[0], 50)
            with next(root.glob("*/events.csv")).open(encoding="utf-8-sig") as file:
                self.assertEqual(len(list(csv.DictReader(file))), count)
            snapshot = root / "restored.sqlite3"
            backup_database(root, snapshot)
            with closing(sqlite3.connect(snapshot)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("SELECT COUNT(*) FROM records").fetchone()[0], count)
            result = dashboard({}, root)
            self.assertEqual(result["incoming"], count)
            with zipfile.ZipFile(io.BytesIO(workbook(result, {}))) as book:
                sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
                namespace = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                for cell, expected in (("B7", str(count)), ("B8", "0")):
                    node = sheet.find(f".//s:c[@r='{cell}']/s:v", namespace)
                    self.assertEqual(node.text, expected)
            with open_session(root / "demo", "Demo", 0) as journal:
                journal.record(value, track=1, direction="in")
            self.assertEqual(dashboard({}, root)["incoming"], count)
            self.assertEqual(dashboard({"mode": "demo"}, root)["incoming"], 1)
