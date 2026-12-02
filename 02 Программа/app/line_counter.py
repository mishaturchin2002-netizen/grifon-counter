from dataclasses import dataclass
from math import hypot


@dataclass
class Track:
    seen: float
    stable: tuple | None = None
    candidate_side: int = 0
    hits: int = 0
    first_candidate: tuple[float, float] | None = None


class LineCounter:
    def __init__(self, p1, p2, inside_side, dead_zone_px, min_hits, max_gap_sec, state_ttl_sec, *, crossing_allowed=None):
        self.p1 = p1
        self.dx, self.dy = p2[0] - p1[0], p2[1] - p1[1]
        self.length = hypot(self.dx, self.dy)
        if (not self.length or inside_side not in (-1, 1) or dead_zone_px < 0
                or min_hits < 1 or not 0 < max_gap_sec <= state_ttl_sec):
            raise ValueError("Invalid line or tracking settings")
        self.inside_side = inside_side
        self.zone = dead_zone_px
        self.min_hits = min_hits
        self.max_gap = max_gap_sec
        self.ttl = state_ttl_sec
        self.tracks = {}
        self.crossing_allowed = crossing_allowed

    def expire(self, now):
        for track_id, track in list(self.tracks.items()):
            if now - track.seen > self.ttl:
                del self.tracks[track_id]

    def update(self, track_id, point, now):
        track = self.tracks.get(track_id)
        if track is None or now - track.seen > self.max_gap:
            track = self.tracks[track_id] = Track(now)
        track.seen = now
        x, y = point[0] - self.p1[0], point[1] - self.p1[1]
        distance = (self.dx * y - self.dy * x) / self.length
        along = (self.dx * x + self.dy * y) / self.length
        side = 0 if abs(distance) <= self.zone else (1 if distance > 0 else -1)
        if side != track.candidate_side:
            track.candidate_side = side
            track.hits = 0
            track.first_candidate = (distance, along)
        if side == 0:
            return None
        track.hits += 1
        previous = track.stable
        if previous is None or side != previous[0]:
            if track.hits < self.min_hits:
                return None
        track.stable = (side, distance, along)
        if previous is None or side == previous[0]:
            return None
        _, old_distance, old_along = previous
        # The confirming point no longer shifts the location of the crossing.
        first_distance, first_along = track.first_candidate
        fraction = old_distance / (old_distance - first_distance)
        crossing = old_along + fraction * (first_along - old_along)
        if 0 <= crossing <= self.length:
            if self.crossing_allowed is not None:
                point_on_line = (self.p1[0] + self.dx * crossing / self.length,
                                 self.p1[1] + self.dy * crossing / self.length)
                if not self.crossing_allowed(point_on_line):
                    return None
            return "in" if side == self.inside_side else "out"
        return None
