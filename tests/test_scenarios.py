import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '02 Программа' / 'app'))

from line_counter import LineCounter
from count_region import CountingRegion


class DemoScenarioTests(unittest.TestCase):
    def test_demo_matches_production_counter(self):
        data = json.loads((ROOT / 'docs/scenarios.json').read_text(encoding='utf-8-sig'))
        s = data['settings']
        for case in data['scenarios']:
            with self.subTest(scenario=case['id']):
                excludes = [[[x / 760, y / 400] for x, y in polygon] for polygon in case.get('excludes', [])]
                mask = CountingRegion({'exclude': excludes}, 761, 401)
                counter = LineCounter(s['p1'], s['p2'], s['inside'], s['zone'],
                                      s['hits'], s['gap'], s['ttl'], crossing_allowed=mask.allows_crossing)
                actual = []
                for frame in case['frames']:
                    counter.expire(frame['time'])
                    for track_id, x, y in frame['points']:
                        if not mask.allows_crossing((x, y)):
                            counter.tracks.pop(track_id, None)
                            continue
                        event = counter.update(track_id, (x, y), frame['time'])
                        if event:
                            actual.append(event)
                self.assertEqual(actual, case['expected'])

