import json
from datetime import datetime
from time import time
from uuid import uuid4

from calibrate_line import write_config
from stats import DATA


class CameraStatus:
    def __init__(self, data=DATA, *, place=None, capacity=None):
        self.place = place
        self.capacity = capacity
        self.path = data / ".live" / f"{uuid4().hex}.json"
        self.last = 0

    def publish(self, inside, *, state="running", force=False):
        now = time()
        if not force and now - self.last < 1:
            return
        self.last = now
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_config(self.path, {"updated": now, "inside": inside, "place": self.place, "state": state,
                                     "capacity": self.capacity})
        except OSError:
            # The live badge may go stale while the session journal continues.
            pass

    def close(self):
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass


def live_status(data=DATA, place=None):
    now = time()
    active = []
    for path in (data / ".live").glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if 0 <= now - record["updated"] <= 10 and (not place or place == record.get("place")):
                active.append(record)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    # There is no agreed way to aggregate simultaneous feeds for the same area.
    source = active[0] if len(active) == 1 else {}
    inside = source.get("inside")
    capacity = source.get("capacity")
    state = "stopped"
    if active:
        states = {record.get("state") for record in active}
        state = "reconnecting" if "reconnecting" in states else ("adjusting" if "adjusting" in states else "running")
    return dict(active=bool(active), inside=inside, state=state, sources=len(active), capacity=capacity, place=source.get("place"),
                updated=max((r["updated"] for r in active), default=None))


def overview(data=DATA):
    from dashboard import dashboard

    today = datetime.now().date().isoformat()
    totals = dashboard({"from": f"{today}T00:00", "to": f"{today}T23:59"}, data)
    return dict(totals["live"], incoming=totals["incoming"], outgoing=totals["outgoing"])
