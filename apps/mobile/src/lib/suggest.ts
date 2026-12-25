import type { Track } from '@downbeat/shared';
import type { Crate } from './actions';

const TEMPO = 0.06; // a song can be played this much faster or slower without sounding wrong
const ENOUGH = 1.5; // of 3

/**
 * The crate whose songs have the most in common with this one on average, out of three things: the
 * genre, the tempo and a key that mixes. With less than half of the three, no crate is suggested.
 */
export function suggestCrate(track: Track, crates: Crate[]): Crate | null {
  let best: Crate | null = null;
  let bestScore = 0;
  for (const crate of crates) {
    if (crate.tracks.length === 0) continue;
    const sum = crate.tracks.reduce((total, other) => total + inCommon(track, other), 0);
    const score = sum / crate.tracks.length;
    if (score >= ENOUGH && score > bestScore) {
      best = crate;
      bestScore = score;
    }
  }
  return best;
}

/** From 0 to 3. What is not known about a song doesn't count. */
function inCommon(a: Track, b: Track): number {
  const genre = a.genre !== null && a.genre === b.genre;
  return Number(genre) + Number(sameTempo(a.bpm, b.bpm)) + Number(keysMix(a, b));
}

/** Half and double count as the same, because a DJ can mix 70 BPM into 140. */
function sameTempo(a: number | null, b: number | null): boolean {
  if (!a || !b) return false;
  return [0.5, 1, 2].some((times) => Math.abs(a / (b * times) - 1) <= TEMPO);
}

/** The same key, a neighbour on the Camelot wheel, or its major or minor. As in mixing/fit.py. */
function keysMix({ key_camelot: a }: Track, { key_camelot: b }: Track): boolean {
  if (!a || !b) return false;
  const around = Math.abs(parseInt(a) - parseInt(b));
  const steps = Math.min(around, 12 - around);
  return steps + Number(a.at(-1) !== b.at(-1)) <= 1;
}
