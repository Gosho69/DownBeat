'use client';

import { useEffect, useRef, useState } from 'react';
import type { Analysis } from '@downbeat/shared';
import { formatTime, sectionName } from '@/lib/format';
import { barNumberStep, type Bands } from '@/lib/waveform';
import { BandCanvas } from './band-canvas';

const BARS_PER_PHRASE = 8;

type Props = {
  analysis: Analysis;
  bands: Bands;
  time: number;
  onSeek: (seconds: number) => void;
  onToggle: () => void;
};

/** The whole song: section names above, the waveform, and a ruler with bar numbers below. */
export function TrackWaveform({ analysis, bands, time, onSeek, onToggle }: Props) {
  const { bars, sections, duration_s: duration } = analysis;
  const percent = (seconds: number) => `${(100 * seconds) / duration}%`;
  const bar = Math.max(
    0,
    bars.findLastIndex((start) => start <= time + 0.01),
  );
  const section = sections.findLast((s) => s.start_s <= time + 0.01);

  function onKeyDown(event: React.KeyboardEvent) {
    if (event.altKey || event.ctrlKey || event.metaKey) return; // Alt + left is "back"
    // One bar per arrow key. The browser's own step would be a hundredth of a second.
    const target = {
      ArrowLeft: bars[Math.max(0, bar - 1)],
      ArrowDown: bars[Math.max(0, bar - 1)],
      ArrowRight: bars[Math.min(bars.length - 1, bar + 1)],
      ArrowUp: bars[Math.min(bars.length - 1, bar + 1)],
    }[event.key];
    if (target !== undefined) onSeek(target);
    else if (event.key === ' ') onToggle();
    else return;
    event.preventDefault();
  }

  return (
    <div>
      {/* On a phone the names would not fit. The list below the player has them too. */}
      <div aria-hidden="true" className="relative hidden h-7 text-label font-semibold sm:block">
        {sections.map((s) => (
          <span
            key={s.start_s}
            style={{ left: percent(s.start_s), width: percent(s.end_s - s.start_s) }}
            className={`absolute inset-y-0 truncate border-l pl-1.5 ${
              s === section ? 'border-text text-text' : 'border-control-edge text-console-muted'
            }`}
          >
            {sectionName(s.label)}
          </span>
        ))}
      </div>

      <div className="relative h-36 has-focus-visible:outline-3 has-focus-visible:outline-offset-4 has-focus-visible:outline-light sm:h-48">
        <BandCanvas bands={bands} />
        {sections.slice(1).map((s) => (
          <div
            key={s.start_s}
            style={{ left: percent(s.start_s) }}
            className="absolute inset-y-0 w-px bg-control-edge"
          />
        ))}
        {/* The played part: the console colour at 65 % leaves 35 % of the waveform. */}
        <div className="absolute inset-y-0 left-0 bg-console/65" style={{ width: percent(time) }} />
        {/* Gold and aqua are equally bright, so the playhead has a dark edge. */}
        <div
          className="absolute -inset-y-1 -ml-0.5 w-1 border-x border-console bg-accent"
          style={{ left: percent(time) }}
        />
        {/* A real slider on top, invisible: clicks, dragging, touch and keys come for free. */}
        <input
          type="range"
          aria-label="Position in the song"
          aria-valuetext={`${formatTime(time)}, bar ${bar + 1}${section ? `, ${section.label}` : ''}`}
          min={0}
          max={duration}
          step={0.01}
          value={time}
          onChange={(event) => onSeek(event.target.valueAsNumber)}
          onKeyDown={onKeyDown}
          className="seek absolute inset-0 size-full cursor-pointer opacity-0"
        />
      </div>

      <Ruler bars={bars} duration={duration} />
    </div>
  );
}

/** A tick for every bar that fits, a longer one for every phrase, and bar numbers. */
function Ruler({ bars, duration }: { bars: number[]; duration: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, []);

  const pixelsPerBar = width / bars.length;
  const numberStep = barNumberStep(pixelsPerBar);
  return (
    <div ref={ref} aria-hidden="true" className="relative mt-1 h-8 font-mono text-label">
      {bars.map((start, i) => {
        const isPhrase = i % BARS_PER_PHRASE === 0;
        if (!isPhrase && pixelsPerBar < 5) return null;
        return (
          <div key={i} className="absolute top-0" style={{ left: `${(100 * start) / duration}%` }}>
            <div
              className={`w-px ${isPhrase ? 'h-2.5 bg-console-muted' : 'h-1.5 bg-control-edge'}`}
            />
            {i % numberStep === 0 && <span className="text-console-muted">{i + 1}</span>}
          </div>
        );
      })}
    </div>
  );
}
