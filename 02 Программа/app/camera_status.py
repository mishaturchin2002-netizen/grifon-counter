import json
from datetime import datetime
from time import time
from uuid import uuid4

from calibrate_line import write_config
from stats import DATA


class CameraStatus:
    def __init__(self, data=DATA):
        self.path = data / ".live" / f"{uuid4().hex}.json"
        self.last = 0

    def publish(self, inside):
        now = time()
        if now - self.last < 1:
            return
        self.last = now
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_config(self.path, {"updated": now, "inside": inside})
        except OSError:
            # The live badge may go stale while the CSV journal continues.
            pass

    def close(self):
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass


def overview(data=DATA):
    from dashboard import dashboard

    today = datetime.now().date().isoformat()
    totals = dashboard({"from": f"{today}T00:00", "to": f"{today}T23:59"}, data)
    now = time()
    active = []
    for path in (data / ".live").glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if 0 <= now - record["updated"] <= 10:
                active.append(record)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return {"active": bool(active), "incoming": totals["incoming"], "outgoing": totals["outgoing"],
            "inside": sum(record["inside"] for record in active) if active else None}
