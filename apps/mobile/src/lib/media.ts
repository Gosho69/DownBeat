// The previews and the analyses of the songs that the screens show now or next. They are downloaded
// ahead into the cache folder, so nobody has to wait and it also works without network.
import type { Analysis } from '@downbeat/shared';
import { Directory, File, Paths } from 'expo-file-system';
import { useSyncExternalStore } from 'react';
import { api, ApiError } from './api';
import { API_URL } from './config';
import { getSession } from './session';

export type Media = {
  analysis: Analysis | null;
  preview: string | null; // address of the MP3 on the phone
  missing: boolean; // the server has no preview of this song
};

const NOTHING: Media = { analysis: null, preview: null, missing: false };

const folder = new Directory(Paths.cache, 'songs');
const listeners = new Set<() => void>();

let media = new Map<number, Media>(); // of the wanted songs
const lists = new Map<string, number[]>(); // what each screen needs
let wanted: number[] = []; // all of it, in the order of the downloads
let failed = new Set<number>();
let working = false;

/**
 * Download what the songs of a screen need, in this order. The screen that is open comes first. The
 * files of songs that no screen needs any more are deleted, so the phone doesn't fill up.
 */
export async function keepReady(screen: string, trackIds: number[], open: boolean) {
  lists.set(screen, trackIds);
  const others = [...lists].filter(([name]) => name !== screen).flatMap(([, ids]) => ids);
  wanted = [...new Set(open ? [...trackIds, ...others] : [...others, ...trackIds])];
  failed = new Set(); // whatever went wrong before gets another chance
  if (working) return; // the loop below goes on with the new list
  working = true;
  try {
    // When the app starts, the screens call this one after the other. Wait for all of them, or the
    // first one would delete what the next one needs.
    await null;
    folder.create({ intermediates: true, idempotent: true });
    for (let next = nextSong(); next !== undefined; next = nextSong()) {
      try {
        await load(next);
      } catch {
        failed.add(next);
      }
    }
    deleteOthers();
  } finally {
    working = false;
  }
}

/** After logging out nothing is needed. */
export function deleteMedia() {
  lists.clear();
  wanted = [];
  folder.create({ intermediates: true, idempotent: true });
  deleteOthers();
}

function nextSong(): number | undefined {
  return wanted.find((id) => {
    const { preview, missing } = media.get(id) ?? NOTHING;
    return !preview && !missing && !failed.has(id);
  });
}

function deleteOthers() {
  for (const file of folder.list()) {
    if (!wanted.includes(parseInt(file.name))) file.delete(); // names are like 12.mp3
  }
  media = new Map([...media].filter(([id]) => wanted.includes(id)));
}

async function load(id: number) {
  update(id, { analysis: await loadAnalysis(id) });
  const preview = await loadPreview(id);
  update(id, { preview, missing: preview === null });
}

function update(id: number, change: Partial<Media>) {
  if (!wanted.includes(id)) return; // swiped away meanwhile
  media.set(id, { ...(media.get(id) ?? NOTHING), ...change });
  listeners.forEach((listener) => listener());
}

async function loadAnalysis(id: number): Promise<Analysis | null> {
  const file = new File(folder, `${id}.json`);
  if (file.exists) return JSON.parse(await file.text());
  try {
    const text = await api(`/tracks/${id}/analysis`);
    const analysis = JSON.parse(text);
    const part = partOf(file);
    await part.write(text);
    part.moveSync(file, { overwrite: true });
    return analysis;
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null; // a card without waveform
    throw error;
  }
}

async function loadPreview(id: number): Promise<string | null> {
  const file = new File(folder, `${id}.mp3`);
  if (file.exists) return file.uri;
  const part = partOf(file);
  const download = () =>
    File.downloadFileAsync(`${API_URL}/tracks/${id}/preview`, part, {
      headers: { Authorization: `Bearer ${getSession()?.accessToken}` },
      idempotent: true,
    });
  try {
    await download().catch(async (error) => {
      if (statusOf(error) !== 401) throw error;
      await api('/auth/me'); // any request will do: it gets a new access token if ours is too old
      await download();
    });
  } catch (error) {
    if (statusOf(error) === 404) return null;
    throw error;
  }
  part.moveSync(file, { overwrite: true });
  return file.uri;
}

/** A file gets its real name only when it is complete, so half a song is never used. */
const partOf = (file: File) => new File(folder, `${file.name}.part`);

/** A failed download says "response has status 404" on iOS and "status: 404" on Android. */
function statusOf(error: unknown): number {
  return Number(/status:? (\d{3})/.exec(String(error))?.[1] ?? 0);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useMedia(trackId: number): Media {
  const read = () => media.get(trackId) ?? NOTHING;
  return useSyncExternalStore(subscribe, read, read);
}
