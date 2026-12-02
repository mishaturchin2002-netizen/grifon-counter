import csv
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import counter as engine
from camera_status import CameraStatus, live_status
from dashboard import dashboard, handler_for
from evaluate import compare
from event_store import DB_NAME, backup_database, export_csv, open_session, read_records
from line_counter import LineCounter
from occupancy import Occupancy
from profile_launcher import launch
from video_source import reconnect, resolve_source


class CountingTests(unittest.TestCase):
    def test_confirmation_after_endpoint_uses_first_point_across(self):
        counter = LineCounter((0, 50), (100, 50), 1, 2, 2, 2, 5)
        points = [(85, 40), (90, 40), (95, 60), (120, 65)]
        actual = [counter.update(1, point, index / 10) for index, point in enumerate(points)]
        self.assertEqual(actual, [None, None, None, "in"])

    def test_independent_simultaneous_crossings(self):
        counter = LineCounter((0, 50), (100, 50), 1, 2, 2, 2, 5)
        for now in (0.0, .1):
            self.assertIsNone(counter.update(1, (30, 40), now))
            self.assertIsNone(counter.update(2, (80, 60), now))
        self.assertIsNone(counter.update(1, (30, 60), .2))
        self.assertIsNone(counter.update(2, (80, 40), .2))
        self.assertEqual(counter.update(1, (30, 60), .3), "in")
        self.assertEqual(counter.update(2, (80, 40), .3), "out")

    def test_evaluation_matches_each_crossing_once_per_direction(self):
        expected = [("in", 1.0), ("in", 1.2), ("out", 3.0)]
        observed = [("in", .95), ("in", .96), ("in", 1.22), ("in", 3.0), ("out", 8.0)]
        result = compare(expected, observed, .07)
        self.assertEqual((result["in"]["tp"], result["in"]["fp"], result["in"]["fn"]), (2, 2, 0))
        self.assertEqual((result["out"]["tp"], result["out"]["fp"], result["out"]["fn"]), (0, 1, 1))


class ProfileTests(unittest.TestCase):
    def test_saved_line_and_selected_starting_count_reach_counter(self):
        config = dict(attraction="default", initial_inside=0,
                      line=dict(p1=[.2, .1], p2=[.4, .9], inside_side=1),
                      place_settings={"Other": {"source": 1, "capacity": 20}})
        saved = dict(p1=[.1, .2], p2=[.3, .8], inside_side=-1)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            setting = root / "config.json"
            profiles = root / "config.profiles.json"
            profiles.write_text(json.dumps({"Other": saved}), encoding="utf-8")
            calls = []
            with patch("profile_launcher.choose_profile", return_value=("start", "Other", False, 4)):
                launch(config, setting, lambda selected, *_: calls.append(selected))
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["line"], saved)
            self.assertEqual((calls[0]["attraction"], calls[0]["source"], calls[0]["capacity"],
                              calls[0]["initial_inside"]), ("Other", 1, 20, 4))


class SourceTests(unittest.TestCase):
    def test_release_failed_attempts(self):
        class Capture:
            def __init__(self, response):
                self.response = response
                self.released = False

            def isOpened(self):
                return True

            def read(self):
                if self.response is None:
                    raise OSError("read failed")
                return self.response

            def release(self):
                self.released = True

        failed = Capture(None)
        empty = Capture((False, None))
        good = Capture((True, object()))
        handles = iter([failed, empty, good])
        delays = []
        self.assertEqual(reconnect(lambda: next(handles), delays.append), (good, good.response[1]))
        self.assertEqual((failed.released, empty.released, good.released), (True, True, False))
        self.assertEqual(delays, [.25, .5, .75])

    def test_stream_gap_drops_track_state_and_marks_estimate_unknown(self):
        class Capture:
            def __init__(self, samples):
                self.samples = iter(samples)

            def isOpened(self):
                return True

            def read(self):
                point = next(self.samples, None)
                return point is not None, (SimpleNamespace(shape=(100, 100), point=point) if point else None)

            def release(self):
                pass

        class Vector:
            def __init__(self, values):
                self.values = values

            def int(self):
                return self

            def cpu(self):
                return self

            def tolist(self):
                return self.values

        class Model:
            def __init__(self, _weights):
                pass

            def track(self, frame, **_options):
                y = frame.point
                return [SimpleNamespace(boxes=SimpleNamespace(id=Vector([1]),
                                         xyxy=Vector([(40, y - 10, 60, y + 10)])))]

        config = dict(source=0, width=100, height=100, model="yolov8n.pt", anchor="center",
                      line=dict(p1=[0, .5], p2=[1, .5], inside_side=1),
                      max_gap_sec=2, state_ttl_sec=5, dead_zone_px=2, min_hits=2,
                      initial_inside=1, snapshot_minutes=5, attraction="Test", imgsz=320, conf=.1, iou=.5)
        before = Capture([40, 40])
        after = Capture([60, 60, 40, 40])
        cv = SimpleNamespace(error=OSError)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "models").mkdir()
            (folder / "models/yolov8n.pt").touch()
            with (patch.dict(sys.modules, {"cv2": cv, "ultralytics": SimpleNamespace(YOLO=Model)}),
                  patch.object(engine, "ROOT", folder),
                  patch.object(engine, "open_capture", side_effect=[before, after, OSError(), OSError(), OSError()]),
                  patch.object(engine, "DATA", folder),
                  patch.object(engine, "CameraStatus", side_effect=lambda **kwargs: CameraStatus(folder, **kwargs)),
                  patch.object(engine, "sleep")):
                with self.assertRaisesRegex(RuntimeError, "Video stopped"):
                    engine.live(config, headless=True)
            _, rows, issues = read_records(folder, include_diagnostics=True)
            events = [row for row in rows if row["direction"]]
            self.assertEqual([(row["direction"], row["inside"]) for row in events], [("out", None)])
            self.assertEqual({issue["code"] for issue in issues}, {"source_lost", "source_restored", "recovery_failed"})

    def test_unsupported_source_rejected(self):
        with self.assertRaises(ValueError):
            resolve_source("http://localhost/live", Path("."))
        self.assertEqual(resolve_source("rtsp://localhost/live", Path("."))[1], "network")


class JournalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_interrupted_session_and_unknown_occupancy(self):
        occupancy = Occupancy(0)
        with self.assertRaisesRegex(RuntimeError, "stop"):
            with open_session(self.root, "Test", 0) as journal:
                occupancy.record("out")
                journal.record(occupancy, track=5, direction="out")
                journal.diagnostic("negative_balance")
                self.assertEqual(len(read_records(self.root)[1]), 1)
                raise RuntimeError("stop")
        session_ids, records, diagnostics = read_records(self.root, include_diagnostics=True)
        self.assertEqual(records[0]["raw_inside"], -1)
        self.assertIsNone(records[0]["inside"])
        self.assertEqual(diagnostics[0]["code"], "negative_balance")
        with closing(sqlite3.connect(self.root / DB_NAME)) as db:
            self.assertEqual(db.execute("SELECT outcome FROM sessions").fetchone()[0], "interrupted")
        exported = self.root / next(iter(session_ids)) / "events.csv"
        exported.unlink()
        export_csv(self.root)
        with exported.open(encoding="utf-8-sig", newline="") as stream:
            self.assertEqual(next(csv.DictReader(stream))["inside"], "")

    def test_hard_process_exit_keeps_committed_event(self):
        code = """
import os
import sys
from event_store import open_session
from occupancy import Occupancy
from profile_launcher import launch
value = Occupancy(0)
with open_session(sys.argv[1], "Test", 0) as journal:
    value.record("in")
    journal.record(value, track=7, direction="in")
    os._exit(23)
"""
        result = subprocess.run([sys.executable, "-B", "-c", code, str(self.root)], cwd=Path(__file__).parent, timeout=10)
        self.assertEqual(result.returncode, 23)
        self.assertFalse(any(self.root.glob("*/events.csv")))
        self.assertEqual(dashboard({}, self.root)["incoming"], 1)
        export_csv(self.root)
        self.assertTrue(any(self.root.glob("*/events.csv")))

    def test_consistent_backup_while_writer_is_open(self):
        occupancy = Occupancy(0)
        target = self.root / "copy.sqlite3"
        with open_session(self.root, "Test", 0) as journal:
            occupancy.record("in")
            journal.record(occupancy, track=1, direction="in")
            backup_database(self.root, target)
            with self.assertRaises(FileExistsError):
                backup_database(self.root, target)
        with closing(sqlite3.connect(target)) as copy:
            self.assertEqual(copy.execute("SELECT inside FROM records").fetchone()[0], 1)

    def test_old_csv_and_sqlite_counted_once_and_test_isolated(self):
        legacy = self.root / "legacy"
        legacy.mkdir()
        (legacy / "events.csv").write_text(
            "timestamp,attraction,track_id,direction,entered,exited,inside\n"
            "broken,same,1,in,1,0,1\n2026-01-01T12:00:00,same,1,in,1,0,1\n"
            "2026-01-01T12:10:00,same,1,garbage,1,0,1\n", encoding="utf-8")
        for folder in (self.root, self.root / "video-tests"):
            occupancy = Occupancy(1)
            with open_session(folder, "same", 1) as journal:
                occupancy.record("out")
                journal.record(occupancy, track=1, direction="out")
        work = dashboard({}, self.root)
        self.assertEqual((work["incoming"], work["outgoing"], work["peak"]), (1, 1, 1))
        test = dashboard({"mode": "test"}, self.root)
        self.assertEqual((test["incoming"], test["outgoing"], test["live"]), (0, 1, None))

    def test_live_capacity_and_reconnect(self):
        status = CameraStatus(self.root, place="Test", capacity=3)
        status.publish(4)
        self.assertEqual((live_status(self.root)["inside"], live_status(self.root)["capacity"]), (4, 3))
        status.publish(None, state="reconnecting", force=True)
        self.assertEqual(live_status(self.root, "Test")["state"], "reconnecting")
        self.assertIsNone(live_status(self.root)["inside"])
        self.assertFalse(live_status(self.root, "Other")["active"])
        status.close()
        self.assertFalse(live_status(self.root)["active"])

    def test_http_json_and_excel_with_key(self):
        occupancy = Occupancy(1)
        with open_session(self.root, "Test", 1) as journal:
            occupancy.record("in")
            journal.record(occupancy, track=3, direction="in")
            journal.diagnostic("source_lost")
        with ThreadingHTTPServer(("127.0.0.1", 0), handler_for("test-secret", self.root)) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01})
            thread.start()
            try:
                url = "http://127.0.0.1:" + str(server.server_port)
                with self.assertRaises(HTTPError) as denied:
                    urlopen(url + "/api/data", timeout=3)
                self.assertEqual(denied.exception.code, 401)
                headers = {"X-Grifon-Key": "test-secret"}
                with self.assertRaises(HTTPError) as invalid_host:
                    urlopen(Request(url + "/api/csv", headers={**headers, "Host": "invalid.test"}), timeout=3)
                self.assertEqual(invalid_host.exception.code, 403)
                with urlopen(Request(url + "/api/csv?place=Test", headers=headers), timeout=3) as resp:
                    self.assertIn("3,in,1,0,2", resp.read().decode("utf-8-sig"))
                with urlopen(Request(url + "/api/data", headers=headers), timeout=3) as resp:
                    payload = json.load(resp)
                self.assertEqual((payload["incoming"], payload["peak"], len(payload["diagnostics"])), (1, 2, 1))
                with urlopen(Request(url + "/api/excel", headers=headers), timeout=3) as resp:
                    with zipfile.ZipFile(io.BytesIO(resp.read())) as book:
                        self.assertIn("xl/worksheets/sheet5.xml", book.namelist())
                        self.assertIn("Диагностика", book.read("xl/workbook.xml").decode())
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
