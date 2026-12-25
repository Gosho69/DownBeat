'use client';

import { useEffect, useMemo, useRef } from 'react';
import type { Analysis, MixPlan } from '@downbeat/shared';
import {
  barIndex,
  bassSwap,
  bassSwapBeat,
  blendBeats,
  clipSections,
  deckBands,
  morphBands,
  type Clip,
  type ClipBar,
} from '@/lib/blend';
import { formatTime, sectionName } from '@/lib/format';
import type { Bands } from '@/lib/waveform';
import { drawBands } from './band-canvas';

const MORPH_MS = 250;

type Props = {
  plan: MixPlan;
  clip: Clip;
  bars: ClipBar[];
  a: Analysis;
  b: Analysis;
  bandsA: Bands;
  bandsB: Bands;
  time: number;
  onSeek: (seconds: number) => void;
  onToggle: () => void;
};

/** The whole clip: A above the middle line and B below it, each as loud as it is in the mix. */
export function BlendView({
  plan,
  clip,
  bars,
  a,
  b,
  bandsA,
  bandsB,
  time,
  onSeek,
  onToggle,
}: Props) {
  const percent = (seconds: number) => `${(100 * seconds) / clip.duration}%`;
  const above = useMemo(
    () => deckBands(plan, clip, 'A', bandsA, a.duration_s),
    [plan, clip, bandsA, a],
  );
  const below = useMemo(
    () => deckBands(plan, clip, 'B', bandsB, b.duration_s),
    [plan, clip, bandsB, b],
  );

  const bar = barIndex(bars, time);
  const blend = blendBeats(plan, clip);
  const start = clip.zero + blend.start * clip.beat;
  const end = clip.zero + blend.end * clip.beat;
  const swap = bassSwap(plan);

  function onKeyDown(event: React.KeyboardEvent) {
    if (event.altKey || event.ctrlKey || event.metaKey) return; // Alt + left is "back"
    // One bar per arrow key. The browser's own step would be a hundredth of a second.
    const target = {
      ArrowLeft: bars[Math.max(0, bar - 1)],
      ArrowDown: bars[Math.max(0, bar - 1)],
      ArrowRight: bars[Math.min(bars.length - 1, bar + 1)],
      ArrowUp: bars[Math.min(bars.length - 1, bar + 1)],
    }[event.key];
    if (target) onSeek(target.start);
    else if (event.key === ' ') onToggle();
    else return;
    event.preventDefault();
  }

  return (
    <div>
      <SectionNames sections={clipSections(a.sections, clip.a)} time={time} percent={percent} />
      <div className="relative my-1.5 h-44 has-focus-visible:outline-3 has-focus-visible:outline-offset-4 has-focus-visible:outline-light sm:h-56">
        <div
          className="absolute inset-y-0 bg-accent/10"
          style={{ left: percent(start), width: percent(end - start) }}
        />
        <BlendCanvas above={above} below={below} />
        <div className="absolute inset-x-0 top-1/2 h-px bg-control-edge" />
        {swap && (
          <div
            className="absolute inset-y-0 border-l border-dashed border-text"
            style={{ left: percent(clip.zero + bassSwapBeat(swap) * clip.beat) }}
          />
        )}
        <Mark left={percent(start)} color="bg-accent" />
        {end > start && <Mark left={percent(end)} color="bg-accent" />}
        <Mark left={percent(time)} color="bg-text" />
        {/* A real slider on top, invisible: clicks, dragging, touch and keys come for free. */}
        <input
          type="range"
          aria-label="Position in the mix"
          aria-valuetext={`${formatTime(time)}, bar ${bars[bar].number}`}
          min={0}
          max={clip.duration}
          step={0.01}
          value={time}
          onChange={(event) => onSeek(event.target.valueAsNumber)}
          onKeyDown={onKeyDown}
          className="seek absolute inset-0 size-full cursor-pointer opacity-0"
        />
      </div>
      <SectionNames sections={clipSections(b.sections, clip.b)} time={time} percent={percent} />
    </div>
  );
}

/** A line over the waveform. Gold, white and aqua are equally bright, so it has a dark edge. */
function Mark({ left, color }: { left: string; color: string }) {
  return (
    <div
      className={`absolute -inset-y-1 -ml-0.5 w-1 border-x border-console ${color}`}
      style={{ left }}
    />
  );
}

type SectionNamesProps = {
  sections: ReturnType<typeof clipSections>;
  time: number;
  percent: (seconds: number) => string;
};

/** The names of one song's sections. The one that plays now lights up. */
function SectionNames({ sections, time, percent }: SectionNamesProps) {
  return (
    <div aria-hidden="true" className="relative h-6 text-label font-semibold">
      {sections.map(({ label, from, to }) => (
        <span
          key={from}
          style={{ left: percent(from), width: percent(to - from) }}
          className={`absolute inset-y-0 truncate border-l pl-1.5 ${
            from <= time + 0.01 && time + 0.01 < to
              ? 'border-text text-text'
              : 'border-control-edge text-console-muted'
          }`}
        >
          {sectionName(label)}
        </span>
      ))}
    </div>
  );
}

/** Draws the two waveforms. A new picture grows out of the one before. */
function BlendCanvas({ above, below }: { above: Bands; below: Bands }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const shown = useRef({ above, below });

  useEffect(() => {
    const canvas = ref.current!;
    const redraw = () => drawBands(canvas, shown.current.above, shown.current.below);
    const observer = new ResizeObserver(redraw);
    observer.observe(canvas);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const canvas = ref.current!;
    const from = shown.current;
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let begin: number | undefined;
    let frame = 0;
    const step = (now: number) => {
      begin ??= now;
      const progress = still ? 1 : Math.min(1, (now - begin) / MORPH_MS);
      const eased = 1 - (1 - progress) ** 3; // quick at first, then it settles
      shown.current = {
        above: morphBands(from.above, above, eased),
        below: morphBands(from.below, below, eased),
      };
      drawBands(canvas, shown.current.above, shown.current.below);
      if (progress < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [above, below]);

  return <canvas ref={ref} aria-hidden="true" className="absolute inset-0 size-full" />;
}
