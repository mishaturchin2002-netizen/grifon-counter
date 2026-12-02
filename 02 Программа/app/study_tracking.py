"""Run labeled ByteTrack-ID fragments through the optional trajectory linker."""
import json
from time import perf_counter
from trajectory import Observation, TrajectoryMemory


def probe(strict):
    cases = [
        ("short_gap", False, .4, 45, True, (1., 0.)),
        ("ambiguous_overlap", True, .4, 47, True, (1., 0.)),
        ("long_gap", False, .9, 45, True, (1., 0.)),
        ("different_color_same_path", False, .4, 45, False, (0., 1.)),
        ("same_color_same_path", False, .4, 45, False, (1., 0.)),
        ("clipped_camera_box", False, .4, 45, True, None),
    ]
    results = []
    for name, two, now, y, same, color in cases:
        memory = TrajectoryMemory(require_appearance=strict)
        for frame in range(3):
            x = 10 + 10 * frame
            people = [Observation(17, (x, 45), 40, 54, (1., 0.))]
            if two:
                people.append(Observation(18, (x, 49), 40, 54, (1., 0.)))
            mapping = memory.update(people, frame / 10)
        matched = memory.update([Observation(42, (50, y), 40, 54, color)], now)[42] == mapping[17]
        results.append(dict(case=name, expected_same_person=same, matched=matched))
    return results


def main():
    report = {}
    for strict in (False, True):
        started = perf_counter()
        count = 1000
        for _ in range(count):
            results = probe(strict)
        time_ms = (perf_counter() - started) * 1000 / count
        report["vNext.3" if strict else "vNext.2"] = dict(
            scenarios=results, set_average_ms=round(time_ms, 3),
            correct=sum(r["matched"] and r["expected_same_person"] for r in results),
            incorrect=sum(r["matched"] and not r["expected_same_person"] for r in results),
            missed=sum(not r["matched"] and r["expected_same_person"] for r in results))
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
