'use client';

import { useEffect, useRef } from 'react';
import type { Bands } from '@/lib/waveform';

// Drawn in this order, each one in front of the last. The heights differ, so that all three can
// be seen when they are loud together.
const LAYERS = [
  { band: 'low', color: '--main-deep', height: 1 },
  { band: 'mid', color: '--main', height: 0.66 },
  { band: 'high', color: '--accent', height: 0.3 },
] as const;

/** The three-band waveform, mirrored around the middle. It fills its parent. */
export function BandCanvas({ bands }: { bands: Bands }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current!;
    // Runs now and after every change of size.
    const observer = new ResizeObserver(() => draw(canvas, bands));
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [bands]);

  return <canvas ref={ref} aria-hidden="true" className="absolute inset-0 size-full" />;
}

function draw(canvas: HTMLCanvasElement, bands: Bands) {
  const scale = window.devicePixelRatio;
  const width = (canvas.width = Math.round(canvas.clientWidth * scale));
  const height = (canvas.height = Math.round(canvas.clientHeight * scale));
  const context = canvas.getContext('2d')!;
  const styles = getComputedStyle(canvas);

  for (const layer of LAYERS) {
    const values = bands[layer.band];
    context.fillStyle = styles.getPropertyValue(layer.color);
    for (let x = 0; x < width; x++) {
      // The loudest value that falls on this pixel.
      const first = Math.floor((x * values.length) / width);
      const last = Math.max(first + 1, Math.floor(((x + 1) * values.length) / width));
      const size = Math.max(...values.slice(first, last)) * layer.height * height;
      context.fillRect(x, (height - size) / 2, 1, size);
    }
  }
}
