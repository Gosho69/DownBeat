// What the connection pages know about the services and their playlists, without React.

import type { PlaylistSong, Service } from '@downbeat/shared';

export const SERVICES: Record<Service, string> = { spotify: 'Spotify', tidal: 'TIDAL' };

export const MAX_CRATE_NAME = 60; // as in backend/src/downbeat/api/schemas.py

/** The service in the address can be anything that someone types. */
export function isService(text: string): text is Service {
  return Object.keys(SERVICES).includes(text);
}

export type Return = { code: string; state: string } | { problem: string };

/** What the service sent back in the address after its login page. Null on a normal visit. */
export function readReturn(search: string): Return | null {
  const params = new URLSearchParams(search);
  const error = params.get('error');
  if (error === 'access_denied') return { problem: 'You cancelled the connection.' };
  if (error) return { problem: 'The connection did not work. Try again.' };
  const code = params.get('code');
  const state = params.get('state');
  return code && state ? { code, state } : null;
}

/** A song with its place in the playlist, because the same song can be in it twice. */
export type PlacedSong = PlaylistSong & { place: number };

export type SongGroups = { found: PlacedSong[]; check: PlacedSong[]; missing: PlacedSong[] };

export function groupSongs(songs: PlaylistSong[]): SongGroups {
  const placed = songs.map((song, place) => ({ ...song, place }));
  return {
    found: placed.filter(({ match }) => match === 'exact' || match === 'strong'),
    check: placed.filter(({ match }) => match === 'check'),
    missing: placed.filter(({ match }) => match === 'none'),
  };
}

/** Title and artist of our file, if they differ from the service's. A wrong match shows there. */
export function otherFileName({ title, artist, track }: PlaylistSong): string | null {
  if (!track || (track.title === title && (track.artist ?? '') === artist)) return null;
  return track.artist ? `${track.title}, ${track.artist}` : track.title;
}

/** The places of the songs that are ticked from the start: the ones we are sure about. */
export function firstTicks(songs: PlaylistSong[]): Set<number> {
  return new Set(groupSongs(songs).found.map(({ place }) => place));
}

/** The same places with one of them added, or taken out if it was there. */
export function toggled(ticks: Set<number>, place: number): Set<number> {
  const next = new Set(ticks);
  if (!next.delete(place)) next.add(place);
  return next;
}

/** The library songs behind the ticks. One that was found twice goes into the crate once. */
export function tickedTracks(songs: PlaylistSong[], ticks: Set<number>): number[] {
  const ids = songs.flatMap(({ track }, place) => (track && ticks.has(place) ? [track.id] : []));
  return [...new Set(ids)];
}

/** The name of the playlist, as far as it fits. */
export function crateName(playlist: string | undefined): string {
  const short = (playlist ?? '')
    .trim()
    .slice(0, MAX_CRATE_NAME)
    .replace(/[\uD800-\uDBFF]$/, ''); // half of an emoji that was cut in two
  return short.trim() || 'Playlist';
}

/** "1 song", "2 songs". */
export function songCount(n: number): string {
  return `${n} ${n === 1 ? 'song' : 'songs'}`;
}
