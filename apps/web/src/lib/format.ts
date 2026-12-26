// Numbers and codes from the API as people read them.

const GENRES = { edm: 'EDM', pop: 'Pop', hiphop: 'Hip-hop', rnb: 'R&B', latin: 'Latin' };

export const GENRE_NAMES: Record<string, string> = GENRES;

/** 83.4 becomes 1:23. */
export function formatTime(seconds: number): string {
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

export function formatSize(bytes: number): string {
  return `${(bytes / 2 ** 20).toFixed(1)} MB`;
}

export function formatTimeLeft(seconds: number): string {
  if (seconds >= 60) return `${Math.ceil(seconds / 60)} min left`;
  return `${Math.max(1, Math.ceil(seconds))} s left`;
}

/** http://creativecommons.org/licenses/by-nc-sa/3.0/ becomes CC BY-NC-SA 3.0. */
export function licenceName(url: string): string {
  const [, kind, version] = url.match(/licenses\/([a-z-]+)\/([\d.]+)/) ?? [];
  return kind ? `CC ${kind.toUpperCase()} ${version}` : 'Licence';
}

export function sectionName(label: string): string {
  return label.charAt(0).toUpperCase() + label.slice(1);
}

/** The API writes "not an audio file: Demo". On the page it is a sentence of its own. */
export function asSentence(text: string): string {
  return `${text.charAt(0).toUpperCase()}${text.slice(1).replace(/\.$/, '')}.`;
}

/** The address of the library with one filter changed. An empty value removes the filter. */
export function withFilter(currentSearch: string, name: 'q' | 'mine', value: string): string {
  const params = new URLSearchParams(currentSearch);
  if (value) params.set(name, value);
  else params.delete(name);
  const query = params.toString(); // params.size would be shorter, but Safari 16 has no size
  return query ? `/library?${query}` : '/library';
}

/** The song id from the address of the studio, or null if there is none. */
export function deckId(value: string | null): number | null {
  return value && /^[1-9]\d*$/.test(value) ? Number(value) : null;
}

/** The address of the studio with these songs on its decks. */
export function studioUrl(a: number | null, b: number | null): string {
  const params = new URLSearchParams();
  if (a !== null) params.set('a', String(a));
  if (b !== null) params.set('b', String(b));
  const query = params.toString();
  return query ? `/studio?${query}` : '/studio';
}

/** Where to go after login. Only our own pages, so a link can't send people to another site. */
export function safeNext(next: string | null): string {
  return next && /^\/(library|tracks|studio|sets|connections)\b/.test(next) ? next : '/library';
}
