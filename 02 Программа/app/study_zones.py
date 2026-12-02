"""Compare a linear threshold with a two-zone rule on fixed toy trajectories."""
import json
from line_counter import LineCounter


def events(sequence, zone):
    tracker = LineCounter((0, 50), (100, 50), 1, zone, 2, 2, 5)
    return [event for i, y in enumerate(sequence) if (event := tracker.update(1, (40, y), .1 * i))]


cases = {
    "full_traverse": ([20, 25, 45, 53, 58, 68, 75], ["in"]),
    "approach_line_and_return": ([20, 25, 48, 54, 55, 48, 30, 25], []),
    "short_true_passage": ([33, 35, 40, 54, 56, 58, 61], ["in"]),
}
if __name__ == "__main__":
    print(json.dumps({name: dict(expected=truth, linear=events(path, 2), two_zones=events(path, 15))
                      for name, (path, truth) in cases.items()}, indent=2))
