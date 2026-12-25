import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { Analysis, MixPlan, Ramp } from '@downbeat/shared';
import {
  bandGains,
  barIndex,
  bassSwap,
  bassSwapBeat,
  blendBeats,
  clipBars,
  clipSections,
  clipTiming,
  controlPosition,
  deckBands,
  fitWord,
  morphBands,
  planFacts,
  plansFit,
} from './blend.ts';

const FLICK = 0.02;

function ramp(
  deck: string,
  control: string,
  start: number,
  end: number,
  from_value: number,
  to_value: number,
): Ramp {
  return { deck, control, start, end, from_value, to_value };
}

// The moves that backend/src/downbeat/mixing/techniques.py makes.
const BASS_SWAP_16 = [
  ramp('B', 'volume', 0, 32, 0, 1),
  ramp('A', 'low', 31, 32, 1, 0),
  ramp('B', 'low', 31, 32, 0, 1),
  ramp('A', 'volume', 32, 64, 1, 0),
];
const EQ_BLEND_16 = [
  ramp('B', 'volume', 0, 32, 0, 1),
  ramp('A', 'low', 32, 48, 1, 0),
  ramp('B', 'low', 32, 48, 0, 1),
  ramp('A', 'mid', 32, 48, 1, 0),
  ramp('A', 'volume', 48, 64, 1, 0),
];
const FILTER_SWEEP_8 = [
  ramp('B', 'volume', 0, 16, 0, 1),
  ramp('A', 'low', 15, 16, 1, 0),
  ramp('B', 'low', 15, 16, 0, 1),
  ramp('A', 'filter', 16, 32, 0, 1),
  ramp('A', 'volume', 28, 32, 1, 0),
];
const ECHO_OUT_LEAD_4 = [
  ramp('A', 'low', -4, -4, 1, 0),
  ramp('A', 'echo', -1, -1, 0, 1),
  ramp('A', 'volume', 0, 0, 1, 0),
  ramp('B', 'volume', -16, 0, 0, 1),
  ramp('B', 'low', -1, 0, 0, 1),
];
const CUT = [ramp('A', 'volume', 0, 0, 1, 0)];

function makePlan(changes: Partial<MixPlan>): MixPlan {
  return {
    technique: 'bass_swap',
    name: 'Bass swap',
    difficulty: 'Intermediate',
    score: 0.8,
    scored_by: 'b0',
    exit_bar: 96,
    entry_bar: 8,
    length_bars: 16,
    lead_bars: 0,
    b_rate: 1,
    beats_match: true,
    reasons: [],
    tutorial: [],
    ramps: BASS_SWAP_16,
    ...changes,
  };
}

/** 200 bars at a steady tempo, the first one at 0. */
function makeSong(bpm: number, camelot = '8A'): Analysis {
  const bar = 240 / bpm;
  return {
    duration_s: 200 * bar,
    genre_group: null,
    bpm,
    steady_tempo: true,
    downbeat_agreement: 1,
    key: 'A minor',
    camelot,
    lufs: -14,
    bars: Array.from({ length: 200 }, (_, i) => i * bar),
    sections: [],
    preview_start_s: 0,
    bar_levels: [],
  };
}

const deckMoves = (ramps: Ramp[], deck: string) => ramps.filter((r) => r.deck === deck);
const factsOf = (plan: MixPlan, a: Analysis, b: Analysis) =>
  planFacts(plan, clipTiming(plan, a, b), a, b);
const isClose = (actual: number, expected: number, limit = 0.001) =>
  assert.ok(Math.abs(actual - expected) < limit, `${actual} is not ${expected}`);

test('a control stays still before, between and after its moves', () => {
  const moves = [ramp('A', 'low', 4, 8, 1, 0), ramp('A', 'low', 12, 16, 0, 1)];
  const at = (beat: number) => controlPosition(moves, 'low', beat, FLICK);
  assert.deepEqual([0, 4, 6, 8, 10, 14, 16, 99].map(at), [1, 1, 0.5, 0, 0, 0.5, 1, 1]);
});

test('a control without moves stays where it starts', () => {
  assert.equal(controlPosition([], 'volume', 3, FLICK), 1);
  assert.equal(controlPosition([], 'filter', 3, FLICK), 0);
});

test('a flick ends on its beat', () => {
  const at = (beat: number) => controlPosition(CUT, 'volume', beat, FLICK);
  assert.equal(at(-0.02), 1);
  isClose(at(-0.01), 0.5);
  assert.equal(at(0), 0);
});

test('a blend without a filter is as loud as blend_levels in the backend says', () => {
  // Two songs with lows at 0 dB, mids at -10 dB and highs at -20 dB in every bar. The numbers
  // are the output of blend_levels in mixing/rules.py for them.
  const expected: [Ramp[], number[]][] = [
    [
      BASS_SWAP_16,
      [
        0.457, 0.489, 0.548, 0.623, 0.703, 0.776, 0.83, 0.86, 0.86, 0.83, 0.776, 0.703, 0.623,
        0.548, 0.489, 0.457,
      ],
    ],
    [
      EQ_BLEND_16,
      [
        0.457, 0.489, 0.548, 0.623, 0.703, 0.776, 0.83, 0.86, 0.85, 0.752, 0.61, 0.507, 0.491, 0.48,
        0.465, 0.455,
      ],
    ],
  ];
  for (const [ramps, levels] of expected) {
    levels.forEach((level, bar) => {
      let power = 0;
      for (const deck of ['A', 'B']) {
        const gains = bandGains(deckMoves(ramps, deck), bar * 4 + 2, FLICK);
        power += gains.low ** 2 + 0.1 * gains.mid ** 2 + 0.01 * gains.high ** 2;
      }
      isClose(10 * Math.log10(power), level);
    });
  }
});

test('the filter takes most of the lows, few of the mids and no highs', () => {
  const moves = [ramp('A', 'filter', -16, 0, 0, 0.7)]; // filter and drop
  const at = (beat: number) => bandGains(moves, beat, FLICK);
  assert.deepEqual(at(-16), { low: 1, mid: 1, high: 1 }); // the knob is still at 0
  // The knob is at 0.4375, so the cutoff is at 20 * 100 ** 0.4375 = 150 Hz.
  isClose(at(-6).low, 0.273);
  isClose(at(-6).mid, 0.998);
  isClose(at(-2).low, 0.057);
  isClose(at(-2).mid, 0.954);
  isClose(at(-2).high, 1);
  const sweep = bandGains(deckMoves(FILTER_SWEEP_8, 'A'), 26, FLICK);
  isClose(sweep.mid, 0.943);
});

test('the clip has 8 bars of A, the blend and 8 bars of B', () => {
  // At 120 BPM a bar is 2 seconds.
  const clip = clipTiming(makePlan({}), makeSong(120), makeSong(120));
  assert.deepEqual([clip.zero, clip.beat, clip.duration], [16, 0.5, 64]);
  assert.deepEqual(clip.a, { songStart: 176, rate: 1, from: 0, to: 48 });
  assert.deepEqual(clip.b, { songStart: 0, rate: 1, from: 16, to: 64 });
});

test('a clip is shorter when A is left before its 8th bar', () => {
  const plan = makePlan({ exit_bar: 3, length_bars: 0, ramps: CUT });
  const a = makeSong(120);
  a.bars = a.bars.map((start) => start + 0.5); // the first beat is not at the very start
  const clip = clipTiming(plan, a, makeSong(120));
  assert.deepEqual([clip.zero, clip.duration, clip.a.songStart], [6.5, 22.5, 0]);
  const bars = clipBars(plan, a, clip);
  assert.deepEqual(bars[0], { number: 1, start: 0.5 });
  assert.deepEqual(bars.at(-1), { number: 11, start: 20.5 });
});

test('bars start where they start in A, and go on evenly after its end', () => {
  const a = makeSong(120);
  a.bars = a.bars.slice(0, 98);
  a.bars[90] += 0.3; // the tempo drifts a little
  const plan = makePlan({});
  const bars = clipBars(plan, a, clipTiming(plan, a, makeSong(120)));
  assert.deepEqual(
    [bars[0], bars.at(-1)],
    [
      { number: 89, start: 0 },
      { number: 120, start: 62 },
    ],
  );
  isClose(bars[2].start, 4.3);
  assert.deepEqual(bars[10], { number: 99, start: 20 });
  assert.equal(bars[barIndex(bars, 4.2)].number, 90);
  assert.equal(bars[barIndex(bars, 4.4)].number, 91);
});

test('B is faded in earlier when the plan has a lead', () => {
  // B at 100 BPM played 20 % faster: its bars of 2.4 s take 2 s.
  const lead = { length_bars: 0, lead_bars: 4, ramps: ECHO_OUT_LEAD_4, b_rate: 1.2 };
  const clip = clipTiming(makePlan(lead), makeSong(120), makeSong(100));
  isClose(clip.b.from, 8);
  isClose(clip.b.songStart + clip.b.from * clip.b.rate, 4 * 2.4); // bar 5 of B
  isClose(clip.b.songStart + clip.zero * clip.b.rate, 8 * 2.4);
  // The lead can't start before the clip does.
  assert.equal(
    clipTiming(makePlan({ ...lead, exit_bar: 2 }), makeSong(120), makeSong(100)).b.from,
    0,
  );
});

test('a song in double time plays at its own speed', () => {
  // Two beats of B (140 BPM) fit in one beat of A (70 BPM). Its rate is still 1, so in the 16
  // bars of the blend 32 bars of B go by.
  const b = makeSong(140);
  const clip = clipTiming(makePlan({}), makeSong(70), b);
  isClose(clip.b.songStart + clip.zero * clip.b.rate, b.bars[8]);
  isClose(clip.b.songStart + clip.a.to * clip.b.rate, b.bars[40]);
});

test('the lows jump from A to B at the bass swap', () => {
  const plan = makePlan({});
  const song = makeSong(120);
  const clip = clipTiming(plan, song, song);
  const loud = Array(2400).fill(1);
  const bands = { low: loud, mid: loud, high: loud };
  const a = deckBands(plan, clip, 'A', bands, song.duration_s);
  const b = deckBands(plan, clip, 'B', bands, song.duration_s);
  const at = (seconds: number) => Math.floor((seconds / clip.duration) * a.low.length);
  assert.equal(a.low[at(31.3)], 1); // the swap is over at 32 s, bar 105
  assert.equal(b.low[at(31.3)], 0);
  assert.equal(a.low[at(32.2)], 0);
  assert.equal(b.low[at(32.2)], 1);
  assert.ok(a.mid[at(32.2)] > 0.9);
  assert.equal(b.mid[at(10)], 0); // before B starts
  assert.equal(a.mid[at(50)], 0); // after A has gone
});

test('each column shows the right part of the song', () => {
  // A song that is loud only in its bars 9 to 12. B plays them right after the switch.
  const plan = makePlan({ length_bars: 0, ramps: CUT });
  const song = makeSong(120);
  const band = Array.from({ length: 2000 }, (_, i) => (i >= 80 && i < 120 ? 1 : 0));
  const bands = { low: band, mid: band, high: band };
  const clip = clipTiming(plan, song, song);
  const heard = deckBands(plan, clip, 'B', bands, song.duration_s).mid;
  assert.equal(heard.length, 600);
  // Loud from second 16 to 24 of the 32 seconds.
  assert.deepEqual([heard.indexOf(1), heard.lastIndexOf(1)], [300, 449]);
});

test('each song is silent while it does not play', () => {
  // In a cut B's fader is always up, and here A's is too, so only the timing can silence them.
  const plan = makePlan({ length_bars: 0, ramps: [] });
  const song = makeSong(120);
  const loud = Array(2400).fill(1);
  const bands = { low: loud, mid: loud, high: loud };
  const clip = clipTiming(plan, song, song);
  const a = deckBands(plan, clip, 'A', bands, song.duration_s).mid;
  const b = deckBands(plan, clip, 'B', bands, song.duration_s).mid;
  assert.deepEqual([a[299], a[300]], [1, 0]);
  assert.deepEqual([b[299], b[300]], [0, 1]);
});

test('a song that plays faster gets through its bars sooner', () => {
  // Only bar 13 of B is loud: 48 to 50 seconds in. B enters at 32 s and plays 20 % faster, so
  // that is 16 / 1.2 = 13.3 s after the switch, which is at 16 s.
  const plan = makePlan({ length_bars: 0, ramps: CUT, b_rate: 1.2, entry_bar: 8 });
  const b = { ...makeSong(60), duration_s: 200 };
  const band = Array.from({ length: 2000 }, (_, i) => (i >= 480 && i < 500 ? 1 : 0));
  const bands = { low: band, mid: band, high: band };
  const clip = clipTiming(plan, makeSong(120), b);
  const loud = deckBands(plan, clip, 'B', bands, 200).mid.indexOf(1);
  isClose((loud / 600) * clip.duration, 29.33, 0.1);
});

test('a sudden move takes 10 ms at any tempo', () => {
  // At 1200 BPM 10 ms are 0.2 beats, so 0.15 beats before the cut A is already going down.
  const plan = makePlan({ exit_bar: 96, length_bars: 0, ramps: CUT });
  const song = makeSong(1200);
  const loud = Array(100).fill(1);
  const bands = { low: loud, mid: loud, high: loud };
  const clip = clipTiming(plan, song, song);
  const a = deckBands(plan, clip, 'A', bands, song.duration_s).mid;
  assert.equal(a[297], 1);
  assert.ok(a[299] < 0.5);
});

test('there is no level after the end of a song', () => {
  const song = { ...makeSong(120), duration_s: 40 };
  const plan = makePlan({});
  const loud = Array(100).fill(1);
  const bands = { low: loud, mid: loud, high: loud };
  const heard = deckBands(plan, clipTiming(plan, song, song), 'B', bands, 40).mid;
  assert.equal(heard.at(-1), 0);
});

test('a picture halfway between two others', () => {
  const from = { low: [0, 1], mid: [1, 1], high: [0, 0] };
  const to = { low: [1, 0], mid: [1, 0], high: [0, 0.5] };
  assert.deepEqual(morphBands(from, to, 0.5), { low: [0.5, 0.5], mid: [1, 0.5], high: [0, 0.25] });
  assert.deepEqual(morphBands(from, to, 1), to);
});

test('sections are cut to the part that is heard', () => {
  const section = (label: string, start_s: number, end_s: number) => ({
    label,
    start_s,
    end_s,
    first_bar: 0,
    n_bars: 1,
  });
  const sections = [section('intro', 0, 10), section('chorus', 10, 50), section('outro', 50, 90)];
  assert.deepEqual(clipSections(sections, { songStart: 20, rate: 1, from: 0, to: 40 }), [
    { label: 'chorus', from: 0, to: 30 },
    { label: 'outro', from: 30, to: 40 },
  ]);
  // Twice as fast, and silent for the first 5 seconds.
  assert.deepEqual(clipSections(sections, { songStart: -10, rate: 2, from: 5, to: 20 }), [
    { label: 'intro', from: 5, to: 10 },
    { label: 'chorus', from: 10, to: 20 },
  ]);
});

test('a section that only touches the clip is left out', () => {
  const outro = { label: 'outro', start_s: 9.999, end_s: 20, first_bar: 0, n_bars: 1 };
  assert.deepEqual(clipSections([outro], { songStart: 0, rate: 1, from: 0, to: 10 }), []);
});

test('facts of a blend', () => {
  const [a, b] = [makeSong(124), makeSong(122, '9A')];
  assert.deepEqual(factsOf(makePlan({ b_rate: 1.016393 }), a, b), [
    { label: 'Blend', value: 'Bars 97 to 112' },
    { label: 'Bass swap', value: 'Bar 105' },
    { label: 'Tempo', value: 'B plays 1.6\u00a0% faster' },
    { label: 'Key', value: '8A to 9A' },
  ]);
});

test('a slow bass swap takes a few bars and is marked in its middle', () => {
  const plan = makePlan({ ramps: EQ_BLEND_16 });
  const facts = factsOf(plan, makeSong(124), makeSong(124));
  assert.deepEqual(facts[1], { label: 'Bass swap', value: 'Bars 105 to 108' });
  assert.equal(bassSwapBeat(bassSwap(plan)!), 40);
  assert.equal(bassSwapBeat(bassSwap(makePlan({}))!), 32);
});

test('facts of a switch', () => {
  const [a, b] = [makeSong(124), makeSong(95, '3B')];
  const lead = makePlan({
    length_bars: 0,
    lead_bars: 4,
    ramps: ECHO_OUT_LEAD_4,
    beats_match: false,
  });
  assert.deepEqual(factsOf(lead, a, b), [
    { label: 'Switch', value: 'Bar 97' },
    { label: 'B fades in', value: '4 bars before' },
    { label: 'Tempo', value: "Beats don't match" },
    { label: 'Key', value: '8A to 3B' },
  ]);
  assert.deepEqual(blendBeats(lead, clipTiming(lead, a, b)), { start: -16, end: 0 });

  const cut = makePlan({ length_bars: 0, ramps: CUT });
  assert.deepEqual(blendBeats(cut, clipTiming(cut, a, b)), { start: 0, end: 0 });
  assert.deepEqual(
    factsOf(cut, a, b).map((fact) => fact.label),
    ['Switch', 'Tempo', 'Key'],
  );
  assert.equal(factsOf(cut, a, b)[1].value, 'B keeps its speed');
});

test('B can start later than the move of its fader', () => {
  // The two bars of B before its entry bar are shorter than A's, about 6 beats of A.
  const [a, b] = [makeSong(100), makeSong(140)];
  const plan = makePlan({
    length_bars: 0,
    lead_bars: 2,
    ramps: [ramp('B', 'volume', -8, 0, 0, 1), ramp('B', 'low', -1, 0, 0, 1)],
    beats_match: false,
  });
  isClose(blendBeats(plan, clipTiming(plan, a, b)).start, -5.714);
  assert.deepEqual(factsOf(plan, a, b)[1], { label: 'B fades in', value: '6 beats before' });
});

test('a switch and lows that move at different times are no bass swap', () => {
  const lows = [ramp('A', 'low', 4, 8, 1, 0), ramp('B', 'low', 4, 8, 0, 1)];
  assert.ok(bassSwap(makePlan({ ramps: lows })));
  assert.equal(bassSwap(makePlan({ ramps: lows, length_bars: 0 })), null);
  assert.equal(bassSwap(makePlan({ ramps: ECHO_OUT_LEAD_4 })), null);
  const laterStart = [lows[0], ramp('B', 'low', 7, 8, 0, 1)];
  assert.equal(bassSwap(makePlan({ ramps: laterStart })), null);
  const laterEnd = [lows[0], ramp('B', 'low', 4, 9, 0, 1)];
  assert.equal(bassSwap(makePlan({ ramps: laterEnd })), null);
});

test('fit words', () => {
  const words = [0.93, 0.8, 0.79, 0.7, 0.69].map((score) => fitWord(score, false));
  assert.deepEqual(words, ['Great', 'Great', 'Good', 'Good', 'Risky']);
});

test('a mix of songs that are a poor match is never called great', () => {
  assert.deepEqual([fitWord(0.93, true), fitWord(0.69, true)], ['Good', 'Risky']);
});

test('a mix no longer fits a song that has too few bars after a new analysis', () => {
  const [a, b] = [makeSong(120), makeSong(120)];
  const plan = makePlan({ exit_bar: 40, entry_bar: 8 });
  const cut = (song: Analysis, bars: number) => ({ ...song, bars: song.bars.slice(0, bars) });
  assert.equal(plansFit([plan], cut(a, 41), cut(b, 9)), true);
  assert.equal(plansFit([plan], cut(a, 40), b), false);
  assert.equal(plansFit([plan], a, cut(b, 8)), false);
  assert.equal(plansFit([makePlan({ exit_bar: 1 }), plan], cut(a, 40), b), false);
});
