// The data the screens read, with the name TanStack Query keeps it under.
import {
  infiniteQueryOptions,
  queryOptions,
  type Query,
  type QueryClient,
} from '@tanstack/react-query';
import type {
  Analysis,
  Connection,
  Crate,
  DjSet,
  DjSetSummary,
  Match,
  Mix,
  MixSummary,
  Playlist,
  PlaylistSongs,
  Service,
  Track,
  User,
} from '@downbeat/shared';
import { api, ApiError, getJson, postJson, sendJson } from './api.ts';
import { setKey, setsKey } from './set-edits.ts';
import { isLocked, isSetUnfinished, nextName } from './sets.ts';
import { measureBands } from './waveform.ts';

const PAGE = 50;
const POLL_MS = 2000;

/** The logged-in user, or null for a guest. The shell sends guests to the login page. */
export const meQuery = queryOptions({
  queryKey: ['me'],
  queryFn: async ({ client }): Promise<User | null> => {
    try {
      const user = await getJson<User>('/auth/me');
      const before = client.getQueryData<User | null>(['me']);
      // Someone else logged in in another tab. Start again, so that no song of the last user stays.
      if (before && before.id !== user.id) window.location.reload();
      return user;
    } catch (error) {
      if (isGuestError(error)) return null;
      throw error;
    }
  },
  staleTime: Infinity,
  refetchOnWindowFocus: 'always', // someone may have logged out or in again in another tab
});

export function isGuestError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}

/** When any request finds out that the session is over, the shell should know. */
export function endSession(client: QueryClient) {
  client.setQueryData(meQuery.queryKey, null);
}

export const tracksQuery = (search: string, mine: boolean) =>
  infiniteQueryOptions({
    queryKey: ['tracks', search, mine],
    queryFn: ({ pageParam }) => {
      const query = new URLSearchParams({ limit: String(PAGE), offset: String(pageParam) });
      if (search) query.set('q', search);
      if (mine) query.set('mine', 'true');
      return getJson<Track[]>(`/tracks?${query}`);
    },
    initialPageParam: 0,
    getNextPageParam: (lastPage, pages) =>
      lastPage.length === PAGE ? pages.length * PAGE : undefined,
  });

export function isUnfinished(track: Track): boolean {
  return track.status === 'queued' || track.status === 'analysing';
}

/** One track. Asked again every 2 seconds for as long as its analysis is not finished. */
export const trackQuery = (id: number) =>
  queryOptions({
    queryKey: ['track', id],
    queryFn: () => getJson<Track>(`/tracks/${id}`),
    refetchInterval: (query: Query<Track>) =>
      query.state.data && isUnfinished(query.state.data) ? POLL_MS : false,
  });

export const analysisQuery = (id: number) =>
  queryOptions({
    queryKey: ['analysis', id],
    queryFn: () => getJson<Analysis>(`/tracks/${id}/analysis`),
    staleTime: Infinity, // an analysis doesn't change
  });

export const matchesQuery = (id: number) =>
  queryOptions({
    queryKey: ['matches', id],
    queryFn: () => getJson<Match[]>(`/tracks/${id}/matches?limit=6`),
  });

/** The whole song, used for both the player and the waveform, so it is downloaded once. */
export const soundQuery = (id: number) =>
  queryOptions({
    queryKey: ['sound', id],
    // The signal stops the download when the page closes.
    queryFn: async ({ signal }) => (await api(`/tracks/${id}/audio`, { signal })).blob(),
    staleTime: Infinity,
    gcTime: 0, // up to 50 MB, so it is dropped when the page closes
  });

export const bandsQuery = (id: number, sound: Blob | undefined) =>
  queryOptions({
    queryKey: ['bands', id],
    queryFn: () => measureBands(sound!),
    enabled: sound !== undefined,
    staleTime: Infinity,
    gcTime: 0, // this query holds on to the sound, so it has to go with it
    retry: false, // a format that the browser can't read stays unreadable
  });

export function isMixUnfinished(mix: MixSummary): boolean {
  return mix.status === 'queued' || mix.status === 'mixing';
}

/** One mix with its five plans. Asked again every 2 seconds until the worker is done with it. */
export const mixQuery = (id: number) =>
  queryOptions({
    queryKey: ['mix', id],
    queryFn: () => getJson<Mix>(`/mixes/${id}`),
    refetchInterval: (query: Query<Mix>) =>
      query.state.data && isMixUnfinished(query.state.data) ? POLL_MS : false,
  });

/** The user's last mixes, the newest first. */
export const mixesQuery = queryOptions({
  queryKey: ['mixes'],
  queryFn: () => getJson<MixSummary[]>('/mixes?limit=10'),
  staleTime: 0, // a mix may have become ready since the last visit
  refetchInterval: (query: Query<MixSummary[]>) =>
    query.state.data?.some(isMixUnfinished) ? POLL_MS : false,
});

/** Ask for five mixes from song A into song B. The worker makes them. */
export async function createMix({ a, b }: { a: number; b: number }): Promise<Mix> {
  return (await postJson('/mixes', { a_id: a, b_id: b })).json();
}

/** The sound of one plan, about a minute. 1 is the first plan in the list. */
export const mixSoundQuery = (id: number, number: number) =>
  queryOptions({
    queryKey: ['mix-sound', id, number],
    queryFn: async ({ signal }) => (await api(`/mixes/${id}/audio/${number}`, { signal })).blob(),
    staleTime: Infinity, // the sound of a finished mix doesn't change
  });

/** The user's sets, the newest first. */
export const setsQuery = queryOptions({
  queryKey: setsKey,
  queryFn: () => getJson<DjSetSummary[]>('/sets'),
  staleTime: 0, // every change on the page of a set changes this list too
  refetchInterval: (query: Query<DjSetSummary[]>) =>
    query.state.data?.some(isLocked) ? POLL_MS : false,
});

/** One set. Asked again every 2 seconds for as long as the worker makes something for it. */
export const setQuery = (id: number) =>
  queryOptions({
    queryKey: setKey(id),
    queryFn: () => getJson<DjSet>(`/sets/${id}`),
    staleTime: 0, // it may have changed in another tab
    refetchInterval: (query: Query<DjSet>) =>
      query.state.data && isSetUnfinished(query.state.data) ? POLL_MS : false,
  });

/** The full mix. `version` changes with every other full mix, see fullMixVersion. */
export const fullMixQuery = (id: number, version: string) =>
  queryOptions({
    queryKey: ['full-mix', id, version],
    queryFn: async ({ client, signal }) => {
      try {
        return await (await api(`/sets/${id}/audio`, { signal })).blob();
      } catch (error) {
        // The set was changed in another tab, so this page shows an old one.
        if (error instanceof ApiError && error.status === 409) {
          client.invalidateQueries({ queryKey: setKey(id) });
        }
        throw error;
      }
    },
    staleTime: Infinity,
    gcTime: 0, // up to 200 MB, so it is dropped when the page closes
  });

export async function createSet(): Promise<DjSet> {
  // Asked again, because the list on the page can miss a set that was just made.
  const sets = await getJson<DjSetSummary[]>('/sets');
  return (await postJson('/sets', { name: nextName(sets) })).json();
}

export async function deleteSet(id: number): Promise<void> {
  try {
    await api(`/sets/${id}`, { method: 'DELETE' });
  } catch (error) {
    // Deleted in another tab already is fine too.
    if (!(error instanceof ApiError && error.status === 404)) throw error;
  }
}

export async function renameSet(id: number, name: string): Promise<DjSet> {
  return (await sendJson('PATCH', `/sets/${id}`, { name })).json();
}

export async function saveSongs(id: number, songs: Track[]): Promise<DjSet> {
  const track_ids = songs.map((song) => song.id);
  return (await sendJson('PUT', `/sets/${id}/tracks`, { track_ids })).json();
}

/** `index` counts from 0, the API counts the transitions from 1. */
export async function saveChoice(id: number, index: number, number: number | null): Promise<DjSet> {
  return (await sendJson('PUT', `/sets/${id}/choices/${index + 1}`, { number })).json();
}

export async function makeTransitions(id: number): Promise<DjSet> {
  return (await api(`/sets/${id}/mixes`, { method: 'POST' })).json();
}

export async function exportSet(id: number): Promise<DjSet> {
  return (await api(`/sets/${id}/render`, { method: 'POST' })).json();
}

/** Both services, connected or not. */
export const connectionsQuery = queryOptions({
  queryKey: ['connections'],
  queryFn: () => getJson<Connection[]>('/connections'),
  staleTime: 0, // a login can expire at any time
});

/** Read something of a service. 409: its login has expired, so its card has to change too. */
async function getFromService<T>(client: QueryClient, path: string): Promise<T> {
  try {
    return await getJson<T>(path);
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) {
      client.invalidateQueries({ queryKey: connectionsQuery.queryKey });
    }
    throw error;
  }
}

/** What we read from a service only lives here, in the memory of the page. Its rules forbid more. */
export const playlistsQuery = (service: Service) =>
  queryOptions({
    queryKey: ['playlists', service],
    queryFn: ({ client }) =>
      getFromService<Playlist[]>(client, `/connections/${service}/playlists`),
  });

/** The songs of a playlist, each with the song of the library that it matches. */
export const playlistSongsQuery = (service: Service, id: string) =>
  queryOptions({
    queryKey: ['playlists', service, id],
    queryFn: ({ client }) =>
      getFromService<PlaylistSongs>(
        client,
        `/connections/${service}/playlists/${encodeURIComponent(id)}/songs`,
      ),
    staleTime: Infinity, // another answer would move the songs under the user's ticks
    gcTime: 0, // compared again on the next visit, because a file may have been uploaded
  });

/** The address of the service's own login page. */
export async function startConnection(service: Service): Promise<string> {
  const answer = await api(`/connections/${service}`, { method: 'POST' });
  return ((await answer.json()) as { url: string }).url;
}

export async function finishConnection(login: {
  code: string;
  state: string;
}): Promise<Connection> {
  return (await postJson('/connections/finish', login)).json();
}

export async function disconnect(service: Service): Promise<void> {
  await api(`/connections/${service}`, { method: 'DELETE' });
}

export async function createCrate(crate: { name: string; track_ids: number[] }): Promise<Crate> {
  return (await postJson('/crates', crate)).json();
}
