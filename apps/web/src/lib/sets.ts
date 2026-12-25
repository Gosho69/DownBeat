// What the set pages know about a set, without React.

import type { DjSet, Track, Transition, TransitionOption } from '@downbeat/shared';

export const MAX_SONGS = 10; // as in backend/src/downbeat/api/schemas.py

/** "Set 1", or the first number that no other set has. */
export function nextName(sets: { name: string }[]): string {
  const names = sets.map((set) => set.name);
  let number = 1;
  while (names.includes(`Set ${number}`)) number++;
  return `Set ${number}`;
}

/** The server makes the full mix and reads the set, so nothing in it can be changed. */
export function isLocked(set: { status: string }): boolean {
  return set.status === 'queued' || set.status === 'rendering';
}

/** The worker is busy with this set, so it is worth asking again. */
export function isSetUnfinished(set: DjSet): boolean {
  return isLocked(set) || set.transitions.some(isBeingMade);
}

function isBeingMade({ status }: Transition): boolean {
  return status === 'queued' || status === 'mixing';
}

function isToDo({ status }: Transition): boolean {
  return status === 'missing' || status === 'failed';
}

type MainAction = {
  does: 'transitions' | 'export' | null; // null: nothing to click now
  label: string;
  working: boolean;
};

/** The one main button of a set. Null when the full mix is there, because then that is to play. */
export function mainAction(set: DjSet): MainAction | null {
  const { status, transitions } = set;
  if (status === 'queued') return { does: null, label: 'Waiting', working: true };
  if (status === 'rendering') return { does: null, label: 'Making the full mix', working: true };
  if (transitions.length === 0) return { does: null, label: 'Make transitions', working: false };
  if (transitions.some(isToDo)) {
    return { does: 'transitions', label: 'Make transitions', working: false };
  }
  const ready = transitions.filter((transition) => transition.status === 'ready').length;
  if (ready < transitions.length) {
    const label = `Making transitions, ${ready} of ${transitions.length} ready`;
    return { does: null, label, working: true };
  }
  if (status === 'ready') return null;
  return { does: set.problem ? null : 'export', label: 'Export full mix', working: false };
}

/** The songs with one of them a place up (-1) or down (1). */
export function moveSong(songs: Track[], id: number, step: -1 | 1): Track[] {
  const from = songs.findIndex((song) => song.id === id);
  const to = from + step;
  if (from === -1 || to < 0 || to >= songs.length) return songs;
  const moved = [...songs];
  [moved[from], moved[to]] = [moved[to], moved[from]];
  return moved;
}

const NO_TRANSITION: Transition = {
  mix_id: null,
  status: 'missing',
  error: null,
  problems: [],
  choice: null,
  picked: false,
  options: [],
};

/** A change to the set makes the full mix wrong, so the server drops it. */
const NO_FULL_MIX = { status: 'draft', error: null, duration_s: null } as const;

export function songsOf(set: DjSet): Track[] {
  return set.tracks.map(({ track }) => track);
}

/** The set as the server will answer it for these songs: neighbours keep their transition. */
export function withSongs(set: DjSet, songs: Track[]): DjSet {
  const pair = (a: Track, b: Track) => `${a.id} ${b.id}`;
  const before = songsOf(set);
  const kept = new Map(set.transitions.map((t, i) => [pair(before[i], before[i + 1]), t]));
  return {
    ...set,
    ...NO_FULL_MIX,
    problem: null,
    n_tracks: songs.length,
    tracks: withoutTimes(songs),
    transitions: songs.slice(1).map((song, i) => kept.get(pair(songs[i], song)) ?? NO_TRANSITION),
  };
}

function withoutTimes(songs: Track[]): DjSet['tracks'] {
  return songs.map((track) => ({ track, start_s: null }));
}

/** The set with another option for one transition. Null is the automatic choice. */
export function withChoice(set: DjSet, index: number, number: number | null): DjSet {
  const before = set.transitions[index];
  const choice = number ?? before.choice; // what the automatic choice is, only the server knows
  const after = { ...before, picked: number !== null, choice };
  const transitions = set.transitions.map((t, i) => (i === index ? after : t));
  if (choice === before.choice) return { ...set, transitions };
  return { ...set, ...NO_FULL_MIX, tracks: withoutTimes(songsOf(set)), transitions };
}

/** The set right after asking for the missing transitions. */
export function withQueuedTransitions(set: DjSet): DjSet {
  const transitions = set.transitions.map((transition) =>
    isToDo(transition) ? { ...NO_TRANSITION, status: 'queued' as const } : transition,
  );
  return { ...set, ...NO_FULL_MIX, transitions };
}

/** The option that is in the full mix. None until all transitions are ready. */
export function chosenOption({ options, choice }: Transition): TransitionOption | undefined {
  return options.find((option) => option.number === choice);
}

export function lengthText(bars: number): string {
  return bars ? `${bars} bars` : 'Switch';
}

/** An option in the menu. Two can have the same name, then their bars tell them apart. */
export function optionLabel(option: TransitionOption, options: TransitionOption[]): string {
  const { number, name, length_bars, exit_bar, entry_bar, fits } = option;
  const isTwice = options.filter((other) => other.name === name).length > 1;
  const parts = [`${number}. ${name}`, lengthText(length_bars)];
  if (isTwice) parts.push(`bar ${exit_bar + 1} to bar ${entry_bar + 1}`);
  if (!fits) parts.push('No room');
  return parts.join(', ');
}

/** Another text for every other full mix: its mixes, and which option of each. */
export function fullMixVersion(set: DjSet): string {
  return set.transitions.map(({ mix_id, choice }) => `${mix_id}-${choice}`).join(' ');
}
