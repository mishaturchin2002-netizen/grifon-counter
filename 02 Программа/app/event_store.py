"""Durable, local session journal. Older CSV directories stay readable by the reports."""
import csv
import logging
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
import tempfile
from uuid import uuid4

LOG = logging.getLogger(__name__)
DB_NAME = "grifon.sqlite3"
FIELDS = ("timestamp", "attraction", "track_id", "direction", "entered", "exited", "inside")
SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, attraction TEXT NOT NULL, started TEXT NOT NULL,
  ended TEXT, outcome TEXT NOT NULL, initial INTEGER
);
CREATE TABLE IF NOT EXISTS records (
  seq INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
  timestamp TEXT NOT NULL, video_seconds REAL, track_id INTEGER,
  direction TEXT CHECK (direction IN ('in','out')), entered INTEGER NOT NULL,
  exited INTEGER NOT NULL, inside INTEGER, raw_inside INTEGER
);
CREATE INDEX IF NOT EXISTS records_by_session ON records(session_id, seq);
CREATE TABLE IF NOT EXISTS diagnostics (
  seq INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
  timestamp TEXT NOT NULL, code TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS session_capacity (
  session_id TEXT PRIMARY KEY REFERENCES sessions(id), capacity INTEGER NOT NULL CHECK (capacity > 0)
);
CREATE TABLE IF NOT EXISTS corrections (
  seq INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
  timestamp TEXT NOT NULL, previous INTEGER, corrected INTEGER NOT NULL, reason TEXT NOT NULL
);
"""


def stamp():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def read_records(folder, *, include_diagnostics=False, include_corrections=False, only=None):
    db = Path(folder) / DB_NAME
    if not db.is_file():
        empty = (set(), [])
        if include_diagnostics:
            empty += ([],)
        if include_corrections:
            empty += ([],)
        return empty
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as con:
        con.row_factory = sqlite3.Row
        with con:
            con.execute("BEGIN")
            condition, args = (" WHERE id=?", (only,)) if only else ("", ())
            known = {r["id"] for r in con.execute("SELECT id FROM sessions" + condition, args)}
            condition = "WHERE r.session_id=?" if only else ""
            capacity_table = con.execute("SELECT 1 FROM sqlite_master WHERE name='session_capacity'").fetchone()
            capacity = "c.capacity" if capacity_table else "NULL"
            join = "LEFT JOIN session_capacity AS c ON c.session_id = r.session_id" if capacity_table else ""
            rows = con.execute(f"""
                SELECT s.id AS session, s.attraction, {capacity} AS capacity, r.*
                FROM records AS r JOIN sessions AS s ON s.id = r.session_id
                {join}
                {condition}
                ORDER BY r.seq DESC
            """, args).fetchall()
            result = (known, rows)
            if include_diagnostics:
                diagnostics = con.execute("""
                    SELECT s.id AS session, s.attraction, d.timestamp, d.code
                    FROM diagnostics AS d JOIN sessions AS s ON s.id = d.session_id
                    WHERE (? IS NULL OR d.session_id=?)
                    ORDER BY d.seq DESC
                """, (only, only)).fetchall()
                result += (diagnostics,)
            if include_corrections:
                table = con.execute("SELECT 1 FROM sqlite_master WHERE name='corrections'").fetchone()
                adjustments = con.execute("""
                    SELECT s.id AS session, s.attraction, c.*
                    FROM corrections AS c JOIN sessions AS s ON s.id = c.session_id
                    WHERE (? IS NULL OR c.session_id=?)
                    ORDER BY c.seq DESC
                """, (only, only)).fetchall() if table else []
                result += (adjustments,)
            return result


@contextmanager
def open_session(folder, attraction, initial, *, capacity=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    session_id = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}"
    with closing(sqlite3.connect(folder / DB_NAME, timeout=5)) as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA synchronous=FULL")
        con.executescript(SCHEMA)
        with con:
            con.execute("INSERT INTO sessions VALUES (?, ?, ?, NULL, 'running', ?)",
                        (session_id, attraction, stamp(), initial))
            if capacity is not None:
                con.execute("INSERT INTO session_capacity VALUES (?,?)", (session_id, capacity))

        class Journal:
            id = session_id

            def record(self, occupancy, *, track=None, direction=None, video_seconds=None):
                with con:
                    con.execute("""
                        INSERT INTO records(session_id,timestamp,video_seconds,track_id,direction,
                                            entered,exited,inside,raw_inside)
                        VALUES (?,?,?,?,?,?,?,?,?)
                    """, (session_id, stamp(), video_seconds, track, direction,
                          occupancy.entered, occupancy.exited, occupancy.estimated, occupancy.raw))

            def correct(self, occupancy, actual, reason, *, video_seconds=None):
                from dataclasses import replace

                if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 200:
                    raise ValueError("Provide a correction reason (1–200 characters)")
                updated = replace(occupancy)
                updated.correct(actual)
                time = stamp()
                with con:
                    con.execute("INSERT INTO corrections(session_id,timestamp,previous,corrected,reason) VALUES (?,?,?,?,?)",
                                (session_id, time, occupancy.estimated, actual, reason.strip()))
                    con.execute("""INSERT INTO records(session_id,timestamp,video_seconds,entered,exited,inside,raw_inside)
                                   VALUES (?,?,?,?,?,?,?)""",
                                (session_id, time, video_seconds, updated.entered, updated.exited, actual, updated.raw))
                return updated

            def diagnostic(self, code):
                with con:
                    con.execute("INSERT INTO diagnostics(session_id,timestamp,code) VALUES (?,?,?)",
                                (session_id, stamp(), code))

        outcome = "completed"
        try:
            yield Journal()
        except BaseException:
            outcome = "interrupted"
            raise
        finally:
            with con:
                con.execute("UPDATE sessions SET ended=?,outcome=? WHERE id=?", (stamp(), outcome, session_id))
            try:
                export_csv(folder, session_id)
            except (OSError, sqlite3.Error):
                LOG.exception("CSV export failed. SQLite remains available.")


def csv_field(value):
    if isinstance(value, str) and (value.lstrip().startswith(("=", "+", "-", "@"))
                                   or value.startswith((chr(9), chr(10), chr(13)))):
        return "'" + value
    return value


def export_csv(folder, only=None):
    """Rebuild compatible CSVs atomically, even for a session interrupted by a hard stop."""
    folder = Path(folder)
    known, rows = read_records(folder, only=only)
    groups = {}
    for row in reversed(rows):
        groups.setdefault(row["session"], []).append(row)
    for key in [only] if only else sorted(known):
        if key not in known:
            continue
        records = groups.get(key, [])
        target = folder / key
        target.mkdir(exist_ok=True)
        for filename, directions in (("events.csv", True), ("load.csv", False)):
            columns = FIELDS if directions else FIELDS[:2] + FIELDS[4:]
            temp = target / (f".{filename}-{uuid4().hex}.tmp")
            try:
                with temp.open("x", encoding="utf-8-sig", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(columns)
                    writer.writerows([csv_field(row[col]) for col in columns]
                                     for row in records if bool(row["direction"]) == directions)
                temp.replace(target / filename)
            finally:
                temp.unlink(missing_ok=True)



def backup_database(folder, target):
    """Copy a consistent snapshot even while a counter writes new events."""
    db = Path(folder) / DB_NAME
    target = Path(target)
    if not db.is_file():
        raise FileNotFoundError("No SQLite journal to back up")
    with target.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as source:
            with closing(sqlite3.connect(target)) as destination:
                source.backup(destination)
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def restore_database(snapshot, folder):
    """Validate the snapshot and restore into a new folder without touching active data."""
    snapshot = Path(snapshot).resolve(strict=True)
    folder = Path(folder)
    with closing(sqlite3.connect(snapshot.as_uri() + "?mode=ro", uri=True, timeout=5)) as source:
        with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
            staged = Path(temp) / DB_NAME
            with closing(sqlite3.connect(staged)) as candidate:
                source.backup(candidate)
                if candidate.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("The backup failed SQLite integrity checks.")
                required = {"sessions": {"id", "attraction", "started", "ended", "outcome", "initial"},
                            "records": {"seq", "session_id", "timestamp", "inside", "entered", "exited",
                                        "raw_inside", "direction", "track_id", "video_seconds"},
                            "diagnostics": {"seq", "session_id", "timestamp", "code"}}
                for table, columns in required.items():
                    existing = {row[1] for row in candidate.execute(f"PRAGMA table_info({table})")}
                    if not columns.issubset(existing):
                        raise ValueError("The file is not a compatible GRIFON journal.")
                if candidate.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("The backup contains invalid session references.")
                candidate.executescript(SCHEMA)
                candidate.execute("PRAGMA journal_mode=DELETE")
            folder.mkdir()
            staged.replace(folder / DB_NAME)
    return folder / DB_NAME
