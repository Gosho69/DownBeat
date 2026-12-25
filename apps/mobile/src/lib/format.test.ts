import type { Analysis, Track } from '@downbeat/shared';
import { describe as describeSong, titleFont, titleSize } from './format';
import { bandsFromBars, barsPath } from './waveform';

test('a title is as large as its space allows, and never larger than its longest word', () => {
  expect(titleSize('Paper Sun', 300, 178)).toBe(52);
  expect(titleSize('Midnight', 300, 178)).toBe(38); // one word that must not break
  expect(titleSize('Paper Sun', 300, 60)).toBeLessThan(52); // no room for two huge lines
  expect(titleSize('A very long title that goes on '.repeat(5), 300, 178)).toBe(20);
});

// Their real widths in the font at size 1, measured with fontTools. 300 is the space on an iPhone.
test.each([
  ['Summer', 6.03],
  ['Shadow', 6.02],
  ['Memory', 6.13],
  ['Window', 5.8],
  ['Mamma', 5.44],
])('%s does not break inside the word', (title, width) => {
  expect(titleSize(title, 300, 178) * width).toBeLessThanOrEqual(300);
});

test('a song is read out without the parts that nobody knows', () => {
  const song = { title: 'Paper Sun', artist: 'Artist three', bpm: 95.6, key_camelot: '11B' };
  expect(describeSong(song as Track)).toBe('Paper Sun, Artist three, 96 BPM, key 11B');
  const unknown = { title: 'Demo', artist: null, bpm: null, key_camelot: null };
  expect(describeSong(unknown as Track)).toBe('Demo');
});

test('every column of the waveform shows the bar that plays there, scaled per band', () => {
  const analysis = {
    duration_s: 4,
    bars: [0, 2],
    bar_levels: [
      [0, -20, -120],
      [-20, 0, -120],
    ],
  } as unknown as Analysis;
  const { low, mid, high } = bandsFromBars(analysis, 4);
  expect(low.map((value) => value.toFixed(1))).toEqual(['1.0', '1.0', '0.1', '0.1']);
  expect(mid.map((value) => value.toFixed(1))).toEqual(['0.1', '0.1', '1.0', '1.0']);
  expect(high).toEqual([0, 0, 0, 0]); // silence is not blown up
});

test('the bars stand around the middle', () => {
  expect(barsPath([1, 0.5], { step: 5, bar: 3, height: 40, size: 1 })).toBe(
    'M0 0.0h3v40.0h-3zM5 10.0h3v20.0h-3z',
  );
});

test('a title in letters that Archivo does not have gets another font', () => {
  expect(titleFont('Café del Año')).toBeNull();
  expect(titleFont('Късно вечер')).toEqual({ fontFamily: 'IBMPlexSans-SemiBold' });
});
