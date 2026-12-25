import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { DjSet, Track, Transition, TransitionOption } from '@downbeat/shared';
import {
  chosenOption,
  fullMixVersion,
  isSetUnfinished,
  mainAction,
  moveSong,
  nextName,
  optionLabel,
  songsOf,
  withChoice,
  withQueuedTransitions,
  withSongs,
} from './sets.ts';

const song = (id: number) => ({ id, title: `Song ${id}` }) as Track;

function option(number: number, changes: Partial<TransitionOption> = {}): TransitionOption {
  return {
    number,
    name: 'Bass swap',
    technique: 'bass_swap',
    difficulty: 'Beginner',
    score: 0.9,
    scored_by: 'b0',
    exit_bar: 112,
    entry_bar: 0,
    length_bars: 16,
    fits: true,
    ...changes,
  };
}

function transition(mix_id: number, changes: Partial<Transition> = {}): Transition {
  return {
    mix_id,
    status: 'ready',
    error: null,
    problems: [],
    choice: 1,
    picked: false,
    options: [option(1), option(2)],
    ...changes,
  };
}

function djSet(ids: number[], changes: Partial<DjSet> = {}): DjSet {
  return {
    id: 1,
    name: 'Set 1',
    status: 'draft',
    error: null,
    duration_s: null,
    created_at: '2026-12-25T12:00:00Z',
    n_tracks: ids.length,
    tracks: ids.map((id) => ({ track: song(id), start_s: null })),
    transitions: ids.slice(1).map((id, i) => transition(10 * ids[i] + id)),
    problem: null,
    ...changes,
  };
}

const withStatuses = (...statuses: Transition['status'][]) =>
  djSet([1, 2, 3, 4, 5].slice(0, statuses.length + 1), {
    transitions: statuses.map((status, i) => transition(i, { status })),
  });

const ids = (songs: Track[]) => songs.map(({ id }) => id);

test('a new set gets the first free number', () => {
  assert.equal(nextName([]), 'Set 1');
  assert.equal(nextName([{ name: 'Set 3' }, { name: 'Party' }, { name: 'Set 1' }]), 'Set 2');
  assert.equal(nextName([{ name: 'Set 10' }]), 'Set 1');
});

test('the main action follows the state of the set', () => {
  const label = (set: DjSet) => mainAction(set)?.label;
  const does = (set: DjSet) => mainAction(set)?.does;

  assert.equal(does(djSet([])), null);
  assert.equal(does(djSet([1])), null);
  assert.equal(does(withStatuses('missing', 'ready')), 'transitions');
  assert.equal(does(withStatuses('mixing', 'failed')), 'transitions');
  assert.equal(
    label(withStatuses('ready', 'mixing', 'queued', 'ready')),
    'Making transitions, 2 of 4 ready',
  );
  assert.equal(does(withStatuses('ready', 'queued')), null);
  assert.equal(does(withStatuses('ready', 'ready')), 'export');
  assert.equal(does(djSet([1, 2], { status: 'failed' })), 'export');
  assert.equal(does(djSet([1, 2], { problem: 'no room' })), null);
  assert.equal(label(djSet([1, 2], { status: 'queued' })), 'Waiting');
  assert.equal(label(djSet([1, 2], { status: 'rendering' })), 'Making the full mix');
  assert.equal(mainAction(djSet([1, 2], { status: 'ready' })), null);
});

test('a set is asked for again only while something is being made', () => {
  assert.equal(isSetUnfinished(withStatuses('ready', 'queued')), true);
  assert.equal(isSetUnfinished(djSet([1, 2], { status: 'rendering' })), true);
  assert.equal(isSetUnfinished(withStatuses('missing', 'failed', 'ready')), false);
});

test('a song moves one place, and not past the ends', () => {
  const songs = [1, 2, 3].map(song);
  assert.deepEqual(ids(moveSong(songs, 3, -1)), [1, 3, 2]);
  assert.deepEqual(ids(moveSong(songs, 1, 1)), [2, 1, 3]);
  assert.equal(moveSong(songs, 1, -1), songs);
  assert.equal(moveSong(songs, 3, 1), songs);
  assert.equal(moveSong(songs, 9, 1), songs);
  assert.deepEqual(ids(songs), [1, 2, 3]);
});

test('neighbours keep their transition in a new order, and the full mix is gone', () => {
  const before = djSet([1, 2, 3, 4], { status: 'ready', duration_s: 600 });
  const after = withSongs(before, [1, 2, 4, 3].map(song));
  assert.deepEqual(
    after.transitions.map(({ mix_id, status }) => [mix_id, status]),
    [
      [12, 'ready'],
      [null, 'missing'],
      [null, 'missing'], // 4 to 3 is another mix than 3 to 4
    ],
  );
  assert.deepEqual(ids(songsOf(after)), [1, 2, 4, 3]);
  assert.equal(after.status, 'draft');
  assert.equal(after.duration_s, null);
  assert.equal(withSongs(before, []).transitions.length, 0);
  assert.equal(withSongs(before, [song(1)]).n_tracks, 1);
});

test('another option drops the full mix, the same one does not', () => {
  const before = djSet([1, 2, 3], { status: 'ready' });
  const other = withChoice(before, 1, 2);
  assert.equal(other.status, 'draft');
  assert.equal(chosenOption(other.transitions[1])?.number, 2);
  assert.equal(other.transitions[1].picked, true);
  assert.equal(other.transitions[0], before.transitions[0]);

  assert.equal(withChoice(before, 1, 1).status, 'ready');
  assert.equal(withChoice(other, 1, null).transitions[1].picked, false);
});

test('only missing and failed transitions are queued', () => {
  const after = withQueuedTransitions(withStatuses('ready', 'missing', 'failed', 'mixing'));
  assert.deepEqual(
    after.transitions.map(({ status }) => status),
    ['ready', 'queued', 'queued', 'mixing'],
  );
});

test('options with the same name are told apart by their bars', () => {
  const cut = option(3, { name: 'Cut', length_bars: 0, fits: false });
  const options = [option(1), option(2, { exit_bar: 100 }), cut];
  assert.equal(optionLabel(options[0], options), '1. Bass swap, 16 bars, bar 113 to bar 1');
  assert.equal(optionLabel(options[1], options), '2. Bass swap, 16 bars, bar 101 to bar 1');
  assert.equal(optionLabel(cut, options), '3. Cut, Switch, No room');
});

test('another full mix has another version', () => {
  const set = djSet([1, 2, 3]);
  assert.equal(fullMixVersion(set), fullMixVersion({ ...set, name: 'Party' }));
  assert.notEqual(fullMixVersion(set), fullMixVersion(withChoice(set, 0, 2)));
  assert.notEqual(fullMixVersion(set), fullMixVersion(djSet([1, 3, 2])));
});
