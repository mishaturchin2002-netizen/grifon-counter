import unittest

from trajectory import Observation, TrajectoryMemory
from occupancy import Occupancy

from line_counter import LineCounter


def ob(track, x, y=45, width=40):
    return Observation(track, (x, y), width, 54)


class MemoryTests(unittest.TestCase):
    def seeded(self, two=False):
        model = TrajectoryMemory()
        for i in range(3):
            frame = [ob(17, 10 + i * 10)]
            if two:
                frame.append(ob(18, 10 + i * 10, 49))
            model.update(frame, i / 10)
        return model

    def test_switch_recovers_counted_crossing(self):
        samples = [
            [ob(17, 10)], [ob(17, 20)], [ob(17, 30)], [],
            [ob(42, 50)], [ob(42, 60)], [ob(42, 70)], [ob(42, 80)],
        ]
        baseline = LineCounter((45, 90), (45, 5), 1, 3, 3, 2, 5)
        candidate = LineCounter((45, 90), (45, 5), 1, 3, 3, 2, 5)
        memory = TrajectoryMemory()
        old, new = [], []
        for i, frame in enumerate(samples):
            now = i / 10
            ids = memory.update(frame, now)
            for o in frame:
                old.append(baseline.update(o.external_id, o.point, now))
                new.append(candidate.update(ids[o.external_id], o.point, now))
        self.assertEqual([x for x in old if x], [])
        self.assertEqual([x for x in new if x], ["in"])
        self.assertEqual(memory.restored, 1)

    def test_two_lost_tracks_are_ambiguous(self):
        model = self.seeded(two=True)
        self.assertEqual(model.update([ob(42, 50, 47)], .4), {42: 3})
        self.assertEqual(model.restored, 0)

    def test_two_new_tracks_cannot_claim_same_identity(self):
        model = self.seeded()
        self.assertEqual(model.update([ob(42, 50), ob(43, 50, 47)], .4), {42: 2, 43: 3})
        self.assertEqual(model.restored, 0)

    def test_still_visible_track_is_not_reused(self):
        model = self.seeded()
        self.assertEqual(model.update([ob(17, 50), ob(42, 50, 48)], .4), {17: 1, 42: 2})

    def test_long_gap_or_wrong_direction_or_size_refuses(self):
        for time, detection in ((1.0, ob(42, 50)), (.4, ob(42, 13)), (.4, ob(42, 50, width=67))):
            with self.subTest(detection=detection, time=time):
                self.assertEqual(self.seeded().update([detection], time), {42: 2})

    def test_old_id_after_recovery_does_not_steal_identity(self):
        model = self.seeded()
        self.assertEqual(model.update([ob(42, 50)], .4), {42: 1})
        self.assertEqual(model.update([ob(17, 53), ob(42, 60)], .5), {17: 2, 42: 1})

    def test_track_state_expires(self):
        self.assertEqual(self.seeded().update([ob(17, 45)], 6), {17: 2})


class OccupancyTests(unittest.TestCase):
    def test_unknown_initial_count_is_not_zero(self):
        value = Occupancy(None)
        value.record("in")
        self.assertIsNone(value.estimated)
        self.assertEqual(value.entered, 1)

    def test_negative_balance_is_retained_and_marks_estimate_unreliable(self):
        value = Occupancy(0)
        value.record("out")
        self.assertEqual(value.raw, -1)
        self.assertIsNone(value.estimated)
        value.record("in")
        self.assertEqual(value.raw, 0)
        self.assertIsNone(value.estimated)

    def test_interrupted_session_retains_arithmetic(self):
        value = Occupancy(4)
        for _ in range(16):
            value.record("in")
        for _ in range(8):
            value.record("out")
        self.assertEqual(value.estimated, 12)
        value.interrupted = True
        self.assertIsNone(value.estimated)
        self.assertEqual(value.raw, 12)
