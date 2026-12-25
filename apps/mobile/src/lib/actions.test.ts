import type { Track } from '@downbeat/shared';
import { applyAction, EMPTY, requestFor, topOf, type Action, type State } from './actions';

const track = (id: number) => ({ id, title: `Song ${id}` }) as Track;
const deck = [1, 2, 3].map((id) => ({ track: track(id), decided: false }));
const start: State = { ...EMPTY, deck };

const after = (...actions: Action[]) => actions.reduce(applyAction, start);
const inbox = (state: State) => state.inbox.map(({ id }) => id);
const top = (state: State) => state.deck![topOf(state.deck!)]?.track.id;

const keep = (id: number): Action => ({ type: 'keep', track: track(id) });
const skip = (id: number): Action => ({ type: 'skip', track: track(id) });
const undo = (trackId: number): Action => ({ type: 'undoSwipe', trackId });
const crate = (crateId: string, name = crateId): Action => ({ type: 'saveCrate', crateId, name });
const drop = (crateId: string): Action => ({ type: 'deleteCrate', crateId });
const add = (crateId: string, id: number): Action => ({
  type: 'addToCrate',
  crateId,
  track: track(id),
});
const remove = (crateId: string, trackId: number): Action => ({
  type: 'removeFromCrate',
  crateId,
  trackId,
});

test('keep fills the inbox in order, skip does not, and both go to the next card', () => {
  const state = after(keep(1), skip(2), keep(3));
  expect(inbox(state)).toEqual([1, 3]);
  expect(topOf(after(keep(1)).deck!)).toBe(1);
  expect(topOf(state.deck!)).toBe(3); // the end
});

test('undo brings back the card and takes the song out of the inbox', () => {
  const state = after(keep(1), keep(2), undo(2));
  expect(inbox(state)).toEqual([1]);
  expect(top(state)).toBe(2);
  expect(top(after(skip(1), undo(1)))).toBe(1);
});

test('a song leaves the inbox when it is filed and returns when it is in no crate any more', () => {
  const filed = [keep(1), crate('a'), crate('b'), add('a', 1), add('b', 1)];
  expect(inbox(after(...filed))).toEqual([]);
  expect(inbox(after(...filed, remove('a', 1)))).toEqual([]); // still in b
  expect(inbox(after(...filed, remove('a', 1), remove('b', 1)))).toEqual([1]);
  expect(inbox(after(...filed, drop('a'), drop('b')))).toEqual([1]);
});

test('a song that is not liked never comes into the inbox', () => {
  const filed = [keep(1), crate('a'), add('a', 1)];
  expect(inbox(after(...filed, undo(1), remove('a', 1)))).toEqual([]);
  expect(inbox(after(...filed, skip(1), drop('a')))).toEqual([]);
  // In a crate since before this phone knew the user: we can't know if it was liked.
  const unknown = { ...start, crates: [{ id: 'a', name: 'a', tracks: [track(9)] }] };
  expect(inbox(applyAction(unknown, remove('a', 9)))).toEqual([]);
});

test('saving a crate again renames it and keeps its songs and its place', () => {
  const state = after(crate('a'), crate('b'), add('a', 1), crate('a', 'Warm-up'));
  expect(state.crates).toEqual([
    { id: 'a', name: 'Warm-up', tracks: [track(1)] },
    { id: 'b', name: 'b', tracks: [] },
  ]);
});

test.each([keep(1), skip(1), undo(1), crate('a'), drop('a'), add('a', 1), remove('a', 1)])(
  'doing it twice changes nothing: %j',
  (action) => {
    const before = after(keep(1), crate('a'), keep(2), add('a', 2));
    const once = applyAction(before, action);
    expect(applyAction(once, action)).toEqual(once);
  },
);

test('every action knows its request', () => {
  expect([keep(1), skip(1), undo(1), crate('a', 'Peak')].map(requestFor)).toEqual([
    { path: '/swipes/1', method: 'PUT', body: { liked: true } },
    { path: '/swipes/1', method: 'PUT', body: { liked: false } },
    { path: '/swipes/1', method: 'DELETE' },
    { path: '/crates/a', method: 'PUT', body: { name: 'Peak' } },
  ]);
  expect([drop('a'), add('a', 1), remove('a', 1)].map(requestFor)).toEqual([
    { path: '/crates/a', method: 'DELETE' },
    { path: '/crates/a/tracks/1', method: 'PUT' },
    { path: '/crates/a/tracks/1', method: 'DELETE' },
  ]);
});
