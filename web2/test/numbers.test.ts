import {test} from 'node:test';
import assert from 'node:assert/strict';
import {clamp} from '../src/numbers';

test('clamp keeps a value within its bounds', () => {
  assert.equal(clamp(5, 0, 10), 5);
  assert.equal(clamp(-3, 0, 10), 0);
  assert.equal(clamp(13, 0, 10), 10);
  assert.equal(clamp(-0.5, -1.95, 1.95), -0.5);
});

test('clamp takes bounds in either order, the range between them', () => {
  assert.equal(clamp(12, 10, 0), 10);
  assert.equal(clamp(-4, 10, 0), 0);
  assert.equal(clamp(7, 10, 0), 7);
});
