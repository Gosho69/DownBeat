// What the screens need to know about crates before they change one.
import type { Track } from '@downbeat/shared';
import type { Action, Crate } from './actions';
import { countTracks } from './format';
import { act } from './sync';
import { colors } from './theme';

// The limits of backend/src/downbeat/api/crates.py and schemas.py. We check them first, because a
// change that the server refuses just disappears from the phone.
const MAX_CRATES = 100;
const MAX_TRACKS = 500;
const MAX_NAME = 60;

/** What is wrong with a name, or nothing. */
export function nameProblem(name: string): string | undefined {
  const { length } = [...name.trim()]; // counts an emoji as one, like Python does
  if (length === 0) return 'Give the crate a name.';
  if (length > MAX_NAME) return `Use at most ${MAX_NAME} characters. This has ${length}.`;
}

/** Why there can't be another crate, or nothing. */
export function newCrateProblem(crates: Crate[]): string | undefined {
  if (crates.length >= MAX_CRATES)
    return `You can have at most ${MAX_CRATES} crates. Delete one to make a new one.`;
}

/** Why so many more songs don't fit into a crate, or nothing. */
export function roomProblem(crate: Crate, more: number): string | undefined {
  const room = MAX_TRACKS - crate.tracks.length;
  if (more <= room) return undefined;
  return room <= 0
    ? `${crate.name} is full. A crate holds at most ${MAX_TRACKS} tracks.`
    : `${crate.name} only has room for ${countTracks(room)}.`;
}

/**
 * Bring back a deleted crate with its songs in the same order. It keeps its id, so this is right
 * whether the server has deleted it already or not.
 */
export function restoreCrate({ id: crateId, name, tracks }: Crate): Action[] {
  return [
    { type: 'saveCrate', crateId, name },
    ...tracks.map((track) => ({ type: 'addToCrate', crateId, track }) as const),
  ];
}

/**
 * Put a song back to where it was in a crate. A song is always added at the end, so the ones that
 * belong after it are taken out and added again behind it.
 */
export function putBack({ id: crateId, tracks }: Crate, track: Track, place: number): Action[] {
  const after = tracks.slice(place).flatMap((next): Action[] => [
    { type: 'removeFromCrate', crateId, trackId: next.id },
    { type: 'addToCrate', crateId, track: next },
  ]);
  return [{ type: 'addToCrate', crateId, track }, ...after];
}

// A crate is deleted on its own page, but the list that opens after it offers the Undo.
let justDeleted: Crate | null = null;

export function deleteCrate(crate: Crate) {
  justDeleted = crate;
  act({ type: 'deleteCrate', crateId: crate.id });
}

/** The crate that was deleted a moment ago. Only the first one who asks gets it. */
export function takeDeleted(): Crate | null {
  const crate = justDeleted;
  justDeleted = null;
  return crate;
}

const COLORS = [colors.light, colors.main, colors.accentFill, colors.mainDeep];

/** The colour follows from the id, so a crate keeps it whatever happens to the others. */
export function crateColor(id: string): string {
  return COLORS[parseInt(id.slice(0, 8), 16) % COLORS.length];
}
