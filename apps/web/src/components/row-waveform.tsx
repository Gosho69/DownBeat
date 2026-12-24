'use client';

import { useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import { analysisQuery } from '@/lib/queries';
import { bandsFromBars } from '@/lib/waveform';
import { BandCanvas } from './band-canvas';

/** The small waveform in a list. It asks for its data when it comes into view for the first time. */
export function RowWaveform({ trackId }: { trackId: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [seen, setSeen] = useState(false);
  const { data: analysis } = useQuery({ ...analysisQuery(trackId), enabled: seen });
  const bands = useMemo(
    () => analysis && bandsFromBars(analysis.bars, analysis.bar_levels, analysis.duration_s, 200),
    [analysis],
  );

  useEffect(() => {
    // Also never reports a waveform that is hidden on a small screen.
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) setSeen(true);
    });
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, []);

  return (
    <div ref={ref} className="relative h-full overflow-hidden rounded-sm bg-console">
      {bands && <BandCanvas bands={bands} />}
    </div>
  );
}
