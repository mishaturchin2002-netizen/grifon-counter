import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {LineCounter} from '../docs/line-counter.js';

const {settings, scenarios} = JSON.parse(
  readFileSync(new URL('../docs/scenarios.json', import.meta.url), 'utf8').replace(/^\uFEFF/, ''),
);

for (const scenario of scenarios) {
  test(scenario.id, () => {
    const counter = new LineCounter({...settings, excludes: scenario.excludes});
    const events = [];
    for (const frame of scenario.frames) {
      counter.expire(frame.time);
      for (const [id, x, y] of frame.points) {
        const event = counter.update(id, [x, y], frame.time);
        if (event) events.push(event);
      }
    }
    assert.deepEqual(events, scenario.expected);
  });
}


test('the exclusion toggle changes the measured result', () => {
  const scenario = scenarios.find(item => item.id === 'exclusion');
  const counter = new LineCounter(settings);
  const result = scenario.frames.flatMap(({time, points}) =>
    points.map(([id, x, y]) => counter.update(id, [x, y], time)).filter(Boolean));
  assert.deepEqual(result, ['in']);
});
