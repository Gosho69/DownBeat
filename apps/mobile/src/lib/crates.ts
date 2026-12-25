// What the screens need to know about crates before they change one.
import type { Action, Crate } from './actions';
import { countTracks } from './format';
import { act } from './sync';
import { colors } from './theme';

// The limits of backend/src/downbeat/api/crates.py and schemas.py. We check them first, because a
// change that the server refuses later is undone, and the user has to do it again.
const MAX_CRATES = 50;
const MAX_TRACKS = 200;
const MAX_NAME = 60;

/** What is wrong with a name, or nothing. */
export function nameProblem(name: string): string | undefined {
  const { length } = [...name.trim()]; // counts an emoji as one, like Python does
  // Pasted text can be only invisible characters. The same rule as VISIBLE in schemas.py.
  if (!/[\p{L}\p{N}\p{P}\p{S}]/u.test(name)) return 'Give the crate a name.';
  if (length > MAX_NAME) return `Use at most ${MAX_NAME} characters. This has ${length}.`;
}

/** Why there can't be a new crate with so many songs, or nothing. */
export function newCrateProblem(crates: Crate[], songs = 0): string | undefined {
  if (songs > MAX_TRACKS)
    return `A crate holds at most ${MAX_TRACKS} tracks. You selected ${songs}.`;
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

/** Bring back a deleted crate with its songs in the same order. */
export function restoreCrate({ id: crateId, name, tracks }: Crate): Action[] {
  return [
    { type: 'saveCrate', crateId, name },
    ...tracks.map((track) => ({ type: 'addToCrate', crateId, track }) as const),
  ];
}

// A crate is deleted on its own page, but the list that opens after it offers the Undo.
let justDeleted: Crate | null = null;

/** False if the phone couldn't save it. */
export function deleteCrate(crate: Crate): boolean {
  if (!act({ type: 'deleteCrate', crateId: crate.id })) return false;
  justDeleted = crate;
  return true;
}

/** The crate that was deleted a moment ago. Only the first one who asks gets it. */
export function takeDeleted(): Crate | null {
  const crate = justDeleted;
  justDeleted = null;
  return crate;
}

const COLORS = [colors.light, colors.main, colors.accentFill, colors.mainDeep];

/** By the place in the list, so two neighbours never look the same. */
export const crateColor = (place: number) => COLORS[place % COLORS.length];
