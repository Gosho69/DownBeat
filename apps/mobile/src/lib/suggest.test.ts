import type { Track } from '@downbeat/shared';
import { suggestCrate } from './suggest';

const song = (genre: string | null, bpm: number | null, key: string | null) =>
  ({ genre, bpm, key_camelot: key }) as Track;
const crate = (name: string, ...tracks: Track[]) => ({ id: name, name, tracks });
const suggested = (track: Track, ...crates: ReturnType<typeof crate>[]) =>
  suggestCrate(track, crates)?.name;

const latin = crate('Latin night', song('latin', 96, '11B'), song('latin', 100, '10B'));
const techno = crate('Peak time', song('edm', 128, '4A'), song('edm', 130, '5A'));

test('the crate with the most in common is suggested, wherever it is in the list', () => {
  expect(suggested(song('latin', 97, '11B'), techno, latin)).toBe('Latin night');
  expect(suggested(song('edm', 127, '4A'), latin, techno)).toBe('Peak time');
});

test('nothing is suggested when nothing fits, or there is nothing to compare with', () => {
  expect(suggested(song('pop', 112, '1A'), techno, latin)).toBeUndefined();
  expect(suggested(song('edm', 127, '4A'), crate('Empty'))).toBeUndefined();
  expect(suggested(song('edm', 127, '4A'))).toBeUndefined();
  expect(suggested(song(null, null, null), crate('?', song(null, null, null)))).toBeUndefined();
});

test('one song in common is not enough in a crate full of others', () => {
  const mixed = crate('Mixed', song('edm', 128, '4A'), ...latin.tracks, ...latin.tracks);
  expect(suggested(song('edm', 128, '4A'), mixed)).toBeUndefined();
});

// Genre and one more: two of three things fit, so the crate is suggested.
test.each([
  [128, true],
  [64, true], // half
  [256, true], // double
  [135, true], // 5.5% faster
  [137, false], // 7%
  [96, false],
])('a song with %i BPM fits to 128: %s', (bpm, fits) => {
  const result = suggested(song('edm', bpm, null), crate('A', song('edm', 128, null)));
  expect(result === 'A').toBe(fits);
});

test.each([
  ['8A', '8A', true],
  ['8A', '9A', true],
  ['12A', '1A', true], // the wheel is round
  ['8A', '8B', true],
  ['8A', '9B', false],
  ['8A', '10A', false],
])('the keys %s and %s mix: %s', (a, b, fits) => {
  const result = suggested(song('edm', null, a), crate('A', song('edm', null, b)));
  expect(result === 'A').toBe(fits);
});
