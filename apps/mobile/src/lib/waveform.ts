// The three-band waveform of a song. The web app draws the same picture, see its lib/waveform.ts.
import type { Analysis } from '@downbeat/shared';

export type Bands = { low: number[]; mid: number[]; high: number[] }; // each from 0 to 1

/** How loud the lows, mids and highs are in each of `columns` equal parts of the song. */
export function bandsFromBars(
  { bars, bar_levels: levels, duration_s: duration }: Analysis,
  columns: number,
): Bands {
  let bar = 0;
  const barOfColumn = Array.from({ length: columns }, (_, column) => {
    const time = ((column + 0.5) * duration) / columns;
    while (bar + 1 < bars.length && bars[bar + 1] <= time) bar++;
    return bar;
  });
  const [low, mid, high] = [0, 1, 2].map((band) =>
    toUnit(barOfColumn.map((i) => (levels[i] ? 10 ** (levels[i][band] / 20) : 0))),
  );
  return { low, mid, high };
}

/** Scale to 0..1 against the loudest part of the same band, or the highs would be too small. */
function toUnit(values: number[]): number[] {
  const loudest = Math.max(...values);
  return values.map((value) => (loudest > 0.001 ? value / loudest : 0)); // 0.001 is silence
}

type Look = { step: number; bar: number; height: number; size: number };

/** One SVG path for a whole band: bars around the middle, the loudest `size` times the height. */
export function barsPath(values: number[], { step, bar, height, size }: Look): string {
  return values
    .map((value, i) => {
      const length = Math.max(1.5, value * size * height); // silence is a thin line
      const top = (height - length) / 2;
      return `M${i * step} ${top.toFixed(1)}h${bar}v${length.toFixed(1)}h-${bar}z`;
    })
    .join('');
}
