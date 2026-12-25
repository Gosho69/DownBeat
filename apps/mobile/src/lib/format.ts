// Numbers and codes from the API as people read them. The web app has the same in lib/format.ts.
import type { Track } from '@downbeat/shared';

/** 83.4 becomes 1:23. */
export function formatTime(seconds: number): string {
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

/** http://creativecommons.org/licenses/by-nc-sa/3.0/ becomes CC BY-NC-SA 3.0. */
export function licenceName(url: string): string {
  const [, kind, version] = url.match(/licenses\/([a-z-]+)\/([\d.]+)/) ?? [];
  return kind ? `CC ${kind.toUpperCase()} ${version}` : 'Licence';
}

export function sectionName(label: string): string {
  return label.charAt(0).toUpperCase() + label.slice(1);
}

/** What a screen reader says for a song. */
export function describe({ title, artist, bpm, key_camelot: key }: Track): string {
  const parts = [title, artist, bpm && `${Math.round(bpm)} BPM`, key && `key ${key}`];
  return parts.filter(Boolean).join(', ');
}

const SIZES = [52, 44, 38, 32, 28, 24, 20];
const LETTER = 0.95; // average width of a capital in Archivo Expanded Black, times the font size
const SPACE = 0.3;

/**
 * The largest font size at which a title fits into `width` and `height`. React Native can shrink a
 * text by itself, but it breaks a long word in two before it does.
 */
export function titleSize(title: string, width: number, height: number): number {
  const words = title.split(/\s+/);
  const fits = (size: number) => {
    let lines = 1;
    let used = 0;
    for (const word of words) {
      const wordWidth = word.length * LETTER * size;
      if (wordWidth > width) return false;
      if (used > 0 && used + SPACE * size + wordWidth > width) {
        lines++;
        used = 0;
      }
      used += (used > 0 ? SPACE * size : 0) + wordWidth;
    }
    return lines * lineHeight(size) <= height;
  };
  return SIZES.find(fits) ?? SIZES[SIZES.length - 1];
}

export const lineHeight = (size: number) => Math.round(size * 0.92);
