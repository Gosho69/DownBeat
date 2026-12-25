// Numbers and codes from the API as people read them. The web app has the same in lib/format.ts.
import type { Track } from '@downbeat/shared';
import type { Media } from './media';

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

/** Why a song can't be heard, or nothing. */
export function previewNote({ preview, missing }: Media, broken: boolean, offline: boolean) {
  if (missing) return 'There is no preview of this song';
  if (broken) return 'This preview can’t be played';
  if (preview) return '';
  return offline ? 'The preview is not on your phone yet' : 'Loading the preview';
}

export const countTracks = (count: number) => `${count} ${count === 1 ? 'track' : 'tracks'}`;

/** What a screen reader says for a song. */
export function describe({ title, artist, bpm, key_camelot: key }: Track): string {
  const parts = [title, artist, bpm && `${Math.round(bpm)} BPM`, key && `key ${key}`];
  return parts.filter(Boolean).join(', ');
}

// Archivo has only Latin letters. In a title like "Нощен град" the phone would use its own thin font.
const NOT_LATIN = /[^\u0000-\u024f\u1e00-\u1eff\u2000-\u20bf]/;

/** The style that gives a title in other letters a font that has them. */
export function titleFont(title: string) {
  return NOT_LATIN.test(title) ? { fontFamily: 'IBMPlexSans-SemiBold' } : null;
}

const SIZES = [52, 44, 38, 32, 28, 24, 20];
const SPACE = 0.3;

/** A little more than the width of a word in capitals of Archivo Expanded Black, at font size 1. */
function wordWidth(word: string): number {
  const widths = [...word.toUpperCase()].map((letter) => {
    if ('MWÆŒ'.includes(letter)) return 1.25;
    return letter === 'I' ? 0.45 : 1.05;
  });
  return widths.reduce((sum, width) => sum + width, 0);
}

/**
 * The largest font size at which a title fits into `width` and `height`. React Native can shrink a
 * text by itself, but it breaks a long word in two before it does.
 */
export function titleSize(title: string, width: number, height: number, largest = 52): number {
  const words = title.split(/\s+/);
  const fits = (size: number) => {
    let lines = 1;
    let used = 0;
    for (const word of words) {
      const needed = wordWidth(word) * size;
      if (needed > width) return false;
      if (used > 0 && used + SPACE * size + needed > width) {
        lines++;
        used = 0;
      }
      used += (used > 0 ? SPACE * size : 0) + needed;
    }
    return lines * lineHeight(size) <= height;
  };
  return SIZES.find((size) => size <= largest && fits(size)) ?? SIZES[SIZES.length - 1];
}

export const lineHeight = (size: number) => Math.round(size * 0.92);
