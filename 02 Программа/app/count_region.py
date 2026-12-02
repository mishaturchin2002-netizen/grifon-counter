"""Optional, normalized camera masks for the counting stage."""
from math import isfinite


def polygon(value):
    if not isinstance(value, list) or len(value) < 3:
        raise ValueError("A counting polygon needs at least three vertices")
    if any(not isinstance(p, (list, tuple)) or len(p) != 2 or
           any(type(c) not in (int, float) or not isfinite(c) or not 0 <= c <= 1 for c in p)
           for p in value):
        raise ValueError("Counting polygon coordinates must be in [0, 1]")
    area = sum(x * v - y * u for (x, y), (u, v) in zip(value, value[1:] + value[:1]))
    if abs(area) < 1e-9:
        raise ValueError("Counting polygon has no area")
    return value


def contains(vertices, point):
    x, y = point
    inside = False
    for (a, b), (c, d) in zip(vertices, vertices[1:] + vertices[:1]):
        if (abs((x - a) * (d - b) - (y - b) * (c - a)) < 1e-9
                and min(a, c) <= x <= max(a, c) and min(b, d) <= y <= max(b, d)):
            return True
        if (b > y) != (d > y) and x < (c - a) * (y - b) / (d - b) + a:
            inside = not inside
    return inside


class CountingRegion:
    def __init__(self, config, width, height):
        self.roi = polygon(config["roi"]) if config.get("roi") is not None else None
        self.exclusions = [polygon(p) for p in config.get("exclude", [])]
        self.max_width = config.get("max_box_width", 1.0)
        self.max_height = config.get("max_box_height", 1.0)
        if any(type(v) not in (float, int) or not 0 < v <= 1 for v in (self.max_width, self.max_height)):
            raise ValueError("Bounding-box limits must be in (0, 1]")
        self.width, self.height = width, height

    def rejection(self, point, bounds):
        reason = self.location_rejection(point)
        if reason:
            return reason
        x1, y1, x2, y2 = bounds
        if (x2 - x1) / self.width > self.max_width or (y2 - y1) / self.height > self.max_height:
            return "box_too_large"
        return None

    def location_rejection(self, point):
        x, y = point[0] / max(1, self.width - 1), point[1] / max(1, self.height - 1)
        if self.roi and not contains(self.roi, (x, y)):
            return "outside_roi"
        if any(contains(p, (x, y)) for p in self.exclusions):
            return "excluded_zone"
        return None

    def allows_crossing(self, point):
        return self.location_rejection(point) is None
