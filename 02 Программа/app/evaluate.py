"""Compare video events with independently annotated crossings."""
import argparse
import csv
import json
from math import isfinite
from pathlib import Path

from event_store import read_records


def validate(events):
    for direction, seconds in events:
        if direction not in ("in", "out") or not isfinite(seconds) or seconds < 0:
            raise ValueError("Every crossing needs in/out and a nonnegative finite timestamp")


def compare(annotations, detected, tolerance):
    if not isfinite(tolerance) or tolerance < 0:
        raise ValueError("Tolerance must be finite and nonnegative")
    validate(annotations + detected)
    result = {}
    for direction in ("in", "out"):
        expected = sorted(seconds for side, seconds in annotations if side == direction)
        actual = sorted(seconds for side, seconds in detected if side == direction)
        i = j = 0
        errors = []
        while i < len(expected) and j < len(actual):
            difference = actual[j] - expected[i]
            if abs(difference) <= tolerance:
                errors.append(difference)
                i += 1
                j += 1
            elif difference < 0:
                j += 1
            else:
                i += 1
        tp = len(errors)
        result[direction] = {
            "tp": tp, "fp": len(actual) - tp, "fn": len(expected) - tp,
            "precision": tp / len(actual) if actual else None,
            "recall": tp / len(expected) if expected else None,
            "f1": (2 * tp / (len(expected) + len(actual))) if expected or actual else None,
            "mean_abs_error_s": round(sum(map(abs, errors)) / tp, 3) if tp else None,
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path, help="CSV with time_s,direction")
    parser.add_argument("journal_folder", type=Path)
    parser.add_argument("--session", required=True)
    parser.add_argument("--tolerance", type=float, default=1.0)
    parser.add_argument("--from-s", type=float, default=0.)
    parser.add_argument("--to-s", type=float)
    args = parser.parse_args()
    try:
        if not isfinite(args.from_s) or args.from_s < 0:
            raise ValueError("Invalid start of evaluation window")
        if args.to_s is not None and (not isfinite(args.to_s) or args.to_s <= args.from_s):
            raise ValueError("Invalid end of evaluation window")
        with args.annotations.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not {"time_s", "direction"}.issubset(reader.fieldnames or ()):
                raise ValueError("Expected columns time_s,direction")
            expected = [(row["direction"], float(row["time_s"])) for row in reader]
        known, records = read_records(args.journal_folder)
        if args.session not in known:
            raise ValueError("Session not found")
        session = [row for row in records if row["session"] == args.session]
        if not any(row["video_seconds"] is not None for row in session):
            raise ValueError("Only sessions from video files have video timestamps")
        observed = [(row["direction"], row["video_seconds"]) for row in session
                    if row["direction"] and row["video_seconds"] is not None]
        def within_window(row):
            seconds = row[1]
            return args.from_s <= seconds and (args.to_s is None or seconds < args.to_s)

        validate(expected + observed)
        result = compare([event for event in expected if within_window(event)],
                         [event for event in observed if within_window(event)], args.tolerance)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
