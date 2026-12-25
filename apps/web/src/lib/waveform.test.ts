import assert from 'node:assert/strict';
import { test } from 'node:test';
import { bandsFromBars, barNumberStep, loudness } from './waveform.ts';

test('loudness is the RMS of each part', () => {
  const samples = new Float32Array([0, 0, 1, -1, 0.5, 0.5]);
  assert.deepEqual(loudness(samples, 3), [0, 1, 0.5]);
});

test('loudness of a sound with fewer samples than columns', () => {
  assert.deepEqual(loudness(new Float32Array([1]), 2), [0, 1]);
});

test('each column gets the level of the bar it falls in', () => {
  // Two bars of 2 seconds. The lows of the second one are 20 dB quieter, which is a tenth.
  const levels = [
    [-10, -20, -100, -100, -100],
    [-30, -20, -100, -100, -100],
  ];
  const bands = bandsFromBars([0, 2], levels, 4, 4);
  assert.deepEqual(
    bands.low.map((value) => Number(value.toFixed(3))),
    [1, 1, 0.1, 0.1],
  );
  assert.deepEqual(bands.mid, [1, 1, 1, 1]);
});

test('a song without bars gives a flat line', () => {
  assert.deepEqual(bandsFromBars([], [], 10, 2).low, [0, 0]);
});

test('bar numbers keep their distance', () => {
  assert.equal(barNumberStep(9), 8);
  assert.equal(barNumberStep(3), 16);
  assert.equal(barNumberStep(0.1), 128);
});
