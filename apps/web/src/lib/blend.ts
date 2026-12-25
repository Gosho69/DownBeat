// The picture of a mix: what is heard of each song at every moment of the preview clip.
// Beats are counted as in backend/src/downbeat/mixing/plan.py: at the tempo of A, and beat 0 is
// the first beat of A's exit bar, where B's entry bar lands on it.

import type { Analysis, MixPlan, Ramp, Section } from '@downbeat/shared';
import type { Bands } from './waveform';

const BEATS_PER_BAR = 4;
const BARS_AROUND = 8; // bars of A before the mix and of B after it, as in render/transition.py
const FLICK_S = 0.01; // a sudden move takes 10 ms, as in render/transition.py
// The CFX filter, as in render/effects.py. It has no single effect on a band, so each band is
// judged by one typical frequency.
const FILTER_START_HZ = 20;
const FILTER_END_HZ = 2000;
const TYPICAL_HZ = { low: 80, mid: 600, high: 5000 };
const COLUMNS = 600; // the same for every plan, so that one picture can turn into another

/** Where the knobs and faders are until their first move. */
const START: Record<string, number> = { volume: 1, low: 1, mid: 1, high: 1, filter: 0 };

/** One song in the clip. At second t of the clip the song itself is at songStart + t * rate. */
type ClipDeck = {
  songStart: number;
  rate: number;
  from: number; // the seconds of the clip in which it plays
  to: number;
};

/** The timing of the clip. Everything in seconds. */
export type Clip = {
  duration: number;
  zero: number; // when beat 0 is
  beat: number; // how long a beat is
  a: ClipDeck;
  b: ClipDeck;
};

export type ClipBar = { number: number; start: number };

/** False for an old mix whose song was analysed again and has fewer bars now. */
export function plansFit(plans: MixPlan[], a: Analysis, b: Analysis): boolean {
  return plans.every((plan) => plan.exit_bar < a.bars.length && plan.entry_bar < b.bars.length);
}

/** The same sums as render_transition in backend/src/downbeat/render/transition.py. */
export function clipTiming(plan: MixPlan, a: Analysis, b: Analysis): Clip {
  const beat = 60 / a.bpm;
  const exit = a.bars[plan.exit_bar];
  const entry = b.bars[plan.entry_bar];
  const zero = Math.min(exit, BARS_AROUND * BEATS_PER_BAR * beat);
  const mixEnd = zero + plan.length_bars * BEATS_PER_BAR * beat;
  const duration = mixEnd + BARS_AROUND * BEATS_PER_BAR * beat;
  const lead = (entry - b.bars[plan.entry_bar - plan.lead_bars]) / plan.b_rate;
  return {
    duration,
    zero,
    beat,
    a: { songStart: exit - zero, rate: 1, from: 0, to: mixEnd },
    b: {
      songStart: entry - zero * plan.b_rate,
      rate: plan.b_rate,
      from: Math.max(0, zero - lead),
      to: duration,
    },
  };
}

/** Position of one control of a deck, from 0 to 1. It stays still between its moves. */
export function controlPosition(
  moves: Ramp[],
  control: string,
  beat: number,
  flick: number,
): number {
  let position: number | undefined;
  for (const move of moves) {
    if (move.control !== control) continue;
    const start = Math.min(move.start, move.end - flick);
    if (beat >= move.end) {
      position = move.to_value;
    } else if (beat > start) {
      const done = (beat - start) / (move.end - start);
      return move.from_value + done * (move.to_value - move.from_value);
    } else {
      return position ?? move.from_value;
    }
  }
  return position ?? START[control];
}

/** Position to loudness, on the curve of the mixer: gain in render/effects.py. */
function gain(position: number): number {
  return Math.sin((position * Math.PI) / 2);
}

/** How much of a frequency the filter lets through: high_pass in render/effects.py. */
function filterGain(hz: number, knob: number): number {
  if (knob === 0) return 1; // off
  const cutoff = FILTER_START_HZ * (FILTER_END_HZ / FILTER_START_HZ) ** knob;
  const ratio = (hz / cutoff) ** 2;
  return ratio / Math.sqrt(1 + ratio ** 2);
}

/**
 * How much of each band of a deck is heard, from 0 to 1, as the renderer plays it. One thing is
 * missing: after an echo out, the echo of A is still heard for a few beats but not drawn.
 */
export function bandGains(moves: Ramp[], beat: number, flick: number) {
  const at = (control: string) => controlPosition(moves, control, beat, flick);
  const fader = gain(at('volume'));
  const heard = (band: keyof Bands) =>
    gain(at(band)) * filterGain(TYPICAL_HZ[band], at('filter')) * fader;
  return { low: heard('low'), mid: heard('mid'), high: heard('high') };
}

/**
 * The waveform of one song over the clip, as loud as the mix makes it. Every song has its own
 * scale (see toUnit in waveform.ts), so the heights of A and B can't be compared with each other.
 */
export function deckBands(
  plan: MixPlan,
  clip: Clip,
  letter: 'A' | 'B',
  song: Bands,
  songDuration: number,
): Bands {
  const deck = letter === 'A' ? clip.a : clip.b;
  const moves = plan.ramps.filter((ramp) => ramp.deck === letter);
  const heard: Bands = { low: [], mid: [], high: [] };
  for (let column = 0; column < COLUMNS; column++) {
    const time = ((column + 0.5) * clip.duration) / COLUMNS;
    const plays = time >= deck.from && time < deck.to;
    const gains = bandGains(moves, (time - clip.zero) / clip.beat, FLICK_S / clip.beat);
    const songTime = deck.songStart + time * deck.rate;
    const place = Math.floor((songTime / songDuration) * song.low.length);
    for (const band of ['low', 'mid', 'high'] as const) {
      // Before the start and after the end of the song there is no level.
      heard[band].push(plays ? (song[band][place] ?? 0) * gains[band] : 0);
    }
  }
  return heard;
}

/** A picture between two others: 0 is the first, 1 is the second. */
export function morphBands(from: Bands, to: Bands, progress: number): Bands {
  const morph = (band: keyof Bands) =>
    to[band].map((height, i) => from[band][i] + progress * (height - from[band][i]));
  return { low: morph('low'), mid: morph('mid'), high: morph('high') };
}

/** The sections of a song that are heard in the clip, with their times in the clip. */
export function clipSections(sections: Section[], deck: ClipDeck) {
  return sections
    .map((section) => ({
      label: section.label,
      from: Math.max(deck.from, (section.start_s - deck.songStart) / deck.rate),
      to: Math.min(deck.to, (section.end_s - deck.songStart) / deck.rate),
    }))
    .filter((section) => section.to - section.from > 0.1); // not one that ends as the clip starts
}

/** The bars that are heard in the clip, with the numbers they have in A, counted from 1. */
export function clipBars(plan: MixPlan, a: Analysis, clip: Clip): ClipBar[] {
  const starts = a.bars.map((start) => start - clip.a.songStart);
  // After the end of A, count on at the same tempo.
  const barLength = BEATS_PER_BAR * clip.beat;
  while (starts.length < plan.exit_bar + plan.length_bars + BARS_AROUND) {
    starts.push(clip.zero + (starts.length - plan.exit_bar) * barLength);
  }
  const edge = 0.05; // seconds, so that rounding adds no bar at either end
  return starts
    .map((start, i) => ({ number: i + 1, start: Math.max(0, start), next: starts[i + 1] }))
    .filter(({ start, next = Infinity }) => next > edge && start < clip.duration - edge)
    .map(({ number, start }) => ({ number, start }));
}

/** The place in `bars` of the bar that plays at this time. */
export function barIndex(bars: ClipBar[], time: number): number {
  return Math.max(
    0,
    bars.findLastIndex(({ start }) => start <= time + 0.01),
  );
}

/** The beats between which both songs are heard. In a cut, both are 0. */
export function blendBeats(plan: MixPlan, clip: Clip): { start: number; end: number } {
  const fadeIn = plan.ramps.find((ramp) => ramp.deck === 'B' && ramp.control === 'volume');
  // The bars of B before its entry bar can be a bit shorter than the move of its fader.
  const bStarts = (clip.b.from - clip.zero) / clip.beat;
  const start = Math.max(fadeIn?.start ?? 0, bStarts);
  return { start: Math.min(0, start), end: plan.length_bars * BEATS_PER_BAR };
}

/** The beats in which A's bass goes out and B's comes in, if that happens during a blend. */
export function bassSwap(plan: MixPlan): { start: number; end: number } | null {
  const [a, b] = ['A', 'B'].map((deck) =>
    plan.ramps.find((ramp) => ramp.deck === deck && ramp.control === 'low'),
  );
  if (!plan.length_bars || !a || !b || a.start !== b.start || a.end !== b.end) return null;
  return { start: a.start, end: a.end };
}

/** A quick swap is done on the first beat of a bar. A slow one is marked in its middle. */
export function bassSwapBeat({ start, end }: { start: number; end: number }): number {
  return end - start <= 1 ? end : (start + end) / 2;
}

/** The plan in a few words. Bars are A's, counted from 1. The tutorial counts from the mix on. */
export function planFacts(plan: MixPlan, clip: Clip, a: Analysis, b: Analysis) {
  const bar = (beat: number) => plan.exit_bar + 1 + beat / BEATS_PER_BAR;
  const bars = (start: number, end: number) => `Bars ${bar(start)} to ${bar(end) - 1}`;
  const blend = blendBeats(plan, clip);
  const swap = bassSwap(plan);
  const facts = [
    plan.length_bars
      ? { label: 'Blend', value: bars(0, blend.end) }
      : { label: 'Switch', value: `Bar ${bar(0)}` },
  ];
  if (swap) {
    const quick = swap.end - swap.start <= 1;
    const value = quick ? `Bar ${bar(swap.end)}` : bars(swap.start, swap.end);
    facts.push({ label: 'Bass swap', value });
  }
  if (blend.start < 0)
    facts.push({ label: 'B fades in', value: `${leadText(-blend.start)} before` });
  facts.push({ label: 'Tempo', value: tempoFact(plan) });
  facts.push({ label: 'Key', value: `${a.camelot} to ${b.camelot}` });
  return facts;
}

/** 16 beats are "4 bars", 5.8 beats are "6 beats". */
function leadText(beats: number): string {
  const whole = Math.round(beats);
  const bars = whole / BEATS_PER_BAR;
  if (!Number.isInteger(bars)) return `${whole} ${whole === 1 ? 'beat' : 'beats'}`;
  return `${bars} ${bars === 1 ? 'bar' : 'bars'}`;
}

function tempoFact(plan: MixPlan): string {
  const change = plan.b_rate - 1;
  if (!plan.beats_match) return "Beats don't match";
  if (Math.abs(change) < 0.0005) return 'B keeps its speed';
  const percent = `${(100 * Math.abs(change)).toFixed(1)}\u00a0%`; // never a line break before %
  return `B plays ${percent} ${change > 0 ? 'faster' : 'slower'}`;
}

/**
 * The score in a word. In the last listening check all 17 mixes from 0.8 were playable. But the
 * score doesn't know everything: when the songs are a poor match (see mixing/fit.py), far fewer
 * mixes were, for example 42 of 72 without matching beats. So we don't promise those are great.
 */
export function fitWord(score: number, hasProblems: boolean): 'Great' | 'Good' | 'Risky' {
  if (score >= 0.8 && !hasProblems) return 'Great';
  return score >= 0.7 ? 'Good' : 'Risky';
}
