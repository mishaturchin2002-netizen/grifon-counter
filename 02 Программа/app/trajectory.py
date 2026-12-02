"""Experimental short-gap association for anonymous ByteTrack observations."""

from dataclasses import dataclass
from math import hypot


@dataclass(frozen=True)
class Observation:
    external_id: int
    point: tuple[int, int]
    width: int
    height: int
    appearance: tuple[float, ...] | None = None


@dataclass
class Track:
    internal_id: int
    observation: Observation
    seen: float
    observations: int = 1
    velocity: tuple[float, float] = (0.0, 0.0)


class TrajectoryMemory:
    """Keep identities only within one run. Reject ambiguous associations in both directions."""

    def __init__(self, *, recovery_gap=0.6, ttl=5.0, margin=0.40, require_appearance=False):
        if not 0 < recovery_gap <= ttl or margin <= 0:
            raise ValueError("Invalid trajectory memory limits")
        self.recovery_gap = recovery_gap
        self.ttl = ttl
        self.require_appearance = require_appearance
        self.margin = margin
        self.tracks = {}
        self.next_id = 1
        self.restored = 0

    def _cost(self, track, observation, now):
        previous = track.observation
        if self.require_appearance:
            a, b = previous.appearance, observation.appearance
            if a is None or b is None or len(a) != len(b):
                return None
            color_change = .5 * sum(abs(u - v) for u, v in zip(a, b))
            if color_change > .38:
                return None
        else:
            color_change = 0
        dt = now - track.seen
        if track.observations < 3 or not 0 < dt <= self.recovery_gap:
            return None
        if not (.67 <= observation.width / previous.width <= 1.5
                and .67 <= observation.height / previous.height <= 1.5):
            return None
        x, y = previous.point
        dx, dy = observation.point[0] - x, observation.point[1] - y
        vx, vy = track.velocity
        width = max(1, previous.width)
        speed = hypot(vx, vy)
        if speed * dt < .12 * width or dx * vx + dy * vy <= 0:
            return None
        error = hypot(dx - vx * dt, dy - vy * dt) / width
        # Limit prediction error and absolute displacement independently.
        if error > .45 or hypot(dx, dy) > min(2.5 * width, speed * dt + .45 * width):
            return None
        return error + .4 * color_change + .25 * abs(observation.height / previous.height - 1) + .15 * dt

    def update(self, observations, now):
        """Return external-to-internal mapping for a complete frame."""
        current = {ob.external_id: ob for ob in observations if ob.width > 0 and ob.height > 0}
        self.tracks = {raw: track for raw, track in self.tracks.items() if now - track.seen <= self.ttl}
        new = set(current) - self.tracks.keys()
        missing = self.tracks.keys() - current.keys()
        costs = {}
        for raw in new:
            for old in missing:
                cost = self._cost(self.tracks[old], current[raw], now)
                if cost is not None:
                    costs[raw, old] = cost
        by_new, by_old = {}, {}
        for (raw, old), cost in costs.items():
            by_new.setdefault(raw, []).append((cost, old))
            by_old.setdefault(old, []).append((cost, raw))

        def unambiguous(groups):
            winners = {}
            for raw, choices in groups.items():
                choices.sort()
                best, candidate = choices[0]
                if len(choices) == 1 or choices[1][0] - best >= self.margin:
                    winners[raw] = candidate
            return winners

        new_winners = unambiguous(by_new)
        old_winners = unambiguous(by_old)
        matches = {raw: old for raw, old in new_winners.items() if old_winners.get(old) == raw}
        for raw in sorted(current):
            ob = current[raw]
            if raw in matches:
                self.tracks[raw] = self.tracks.pop(matches[raw])
                self.restored += 1
            track = self.tracks.get(raw)
            if track is None:
                self.tracks[raw] = Track(self.next_id, ob, now)
                self.next_id += 1
                continue
            dt = now - track.seen
            if dt > 0:
                speed = tuple((v - u) / dt for u, v in zip(track.observation.point, ob.point))
                track.velocity = speed if track.observations == 1 else tuple(
                    .65 * new + .35 * old for new, old in zip(speed, track.velocity)
                )
            track.observation = ob
            track.seen = now
            track.observations += 1
        return {raw: self.tracks[raw].internal_id for raw in current}
