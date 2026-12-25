import type { Track } from '@downbeat/shared';
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { Component } from 'react';
import CratePage from '@/app/(tabs)/crates/[id]';
import Crates from '@/app/(tabs)/crates/index';
import Organise from '@/app/(tabs)/organise';
import type { Action } from '@/lib/actions';
import { usePlayer } from '@/lib/player';
import { setSession } from '@/lib/session';
import { act as change, getLibrary, logOut, sync } from '@/lib/sync';

let mockId = '';
const mockRouter = { navigate: jest.fn(), dismissTo: jest.fn() };
jest.mock('expo-router', () => ({
  Link: 'Text',
  useIsFocused: () => true,
  useFocusEffect: (effect: () => void) =>
    jest.requireActual<typeof import('react')>('react').useEffect(effect, [effect]),
  useLocalSearchParams: () => ({ id: mockId }),
  useRouter: () => mockRouter,
}));
jest.mock('expo-network', () => ({ addNetworkStateListener: jest.fn() }));
jest.mock('expo-secure-store', () => ({ getItem: () => null, setItem: () => {} }));
jest.mock('expo-sqlite', () => ({
  openDatabaseSync: () => jest.requireActual('@/lib/test-database').openTestDatabase(),
}));
jest.mock('@/lib/media', () => ({
  keepReady: jest.fn(),
  useMedia: (id: number) => ({ analysis: null, preview: id ? `${id}.mp3` : null, missing: false }),
}));
const mockToggle = jest.fn();
jest.mock('@/lib/player', () => ({
  usePlayer: jest.fn(() => ({ playing: false, broken: false, toggle: mockToggle })),
}));

// Under Jest a view is a component without a place on the screen.
Object.assign(Component.prototype, {
  getBoundingClientRect: () => ({ x: 0, y: 0, width: 100, height: 100 }),
});

const song = (id: number) => ({ id, title: `Song ${id}`, bpm: null }) as Track;
const keep = (id: number): Action => ({ type: 'keep', track: song(id) });
const crate = (crateId: string, name = crateId): Action => ({ type: 'saveCrate', crateId, name });
const add = (crateId: string, id: number): Action => ({
  type: 'addToCrate',
  crateId,
  track: song(id),
});
const range = (from: number, to: number) =>
  Array.from({ length: to - from + 1 }, (_, i) => from + i);

const button = (name: string | RegExp) => screen.getByRole('button', { name });
const press = (name: string | RegExp) => fireEvent.press(button(name));
const pause = () => act(() => jest.advanceTimersByTimeAsync(500));
const place = () => screen.getByLabelText(/^Song \d+ of/).props['aria-label'];
const inbox = () => getLibrary().state.inbox.map(({ id }) => id);
const crates = () =>
  getLibrary().state.crates.map(({ name, tracks }) => [name, tracks.map(({ id }) => id)]);

/** Type a name into the sheet. */
async function name(text: string, save: string) {
  await fireEvent.changeText(screen.getByLabelText('Name'), text);
  await press(save);
}

beforeEach(async () => {
  jest.useFakeTimers();
  globalThis.fetch = jest.fn(async () => new Response('[]')) as unknown as typeof fetch;
  const user = { id: 1, email: 'a@b.c', role: 'user' };
  setSession({ accessToken: 'a', refreshToken: 'r', user });
  await sync();
  // From here on without network, so the changes stay visible.
  globalThis.fetch = jest.fn(() => Promise.reject(new TypeError('Network request failed')));
  jest.clearAllMocks();
});

afterEach(() => {
  logOut();
  jest.useRealTimers();
});

describe('organise', () => {
  test('a tap files the song and the next one comes, a double tap files only one', async () => {
    change(keep(1), keep(2), keep(3), crate('a'), crate('b'));
    await render(<Organise />);
    expect(place()).toBe('Song 1 of 3');
    await press('a, 0 tracks');
    await press(/^b/);
    expect(crates()).toEqual([
      ['a', [1]],
      ['b', []],
    ]);
    expect(button('Song 2')).toBeOnTheScreen();
    expect(place()).toBe('Song 1 of 2');
    await pause();
    await press(/^b/);
    expect(inbox()).toEqual([3]);
  });

  test('two taps before the screen is drawn again file one song', async () => {
    change(keep(1), keep(2), crate('a'));
    await render(<Organise />);
    const { onClick } = button('a, 0 tracks').props;
    const event = { stopPropagation: () => {}, nativeEvent: {} };
    await act(async () => {
      onClick(event);
      onClick(event);
    });
    expect(crates()).toEqual([['a', [1]]]);
  });

  test('undo takes the song out again, and it is the current one', async () => {
    change(keep(1), keep(2), keep(3), crate('a'));
    await render(<Organise />);
    await press(/^a/);
    await press('Undo');
    expect(button('Song 1')).toBeOnTheScreen();
    expect(crates()).toEqual([['a', []]]);
    expect(screen.queryByText('Undo')).toBeNull();
  });

  test('later moves a song to the end, and after the last one they start again', async () => {
    change(keep(1), keep(2), keep(3), crate('a'));
    await render(<Organise />);
    await press('Later');
    await press('Later'); // too soon
    expect(button('Song 2')).toBeOnTheScreen();
    expect(place()).toBe('Song 2 of 3');
    await pause();
    await press(/^a/);
    expect(place()).toBe('Song 2 of 2');
    expect(button('Song 3')).toBeOnTheScreen();
    await pause();
    await fireEvent(button('Song 3'), 'accessibilityAction', {
      nativeEvent: { actionName: 'later' },
    });
    expect(place()).toBe('Song 1 of 2');
    expect(button('Song 1')).toBeOnTheScreen();
    await pause();
    await press(/^a/);
    expect(screen.queryByText('Later')).toBeNull(); // the last one has nothing to wait for
  });

  test('a new crate gets the song at once, and only with a good name', async () => {
    change(keep(1));
    await render(<Organise />);
    await press('New crate');
    await name('   ', 'Create and add the song');
    expect(screen.getByText('Give the crate a name.')).toBeOnTheScreen();
    await name('x'.repeat(61), 'Create and add the song');
    expect(screen.getByText(/at most 60 characters/)).toBeOnTheScreen();
    expect(crates()).toEqual([]);
    await name(` ${'🌊'.repeat(60)} `, 'Create and add the song');
    expect(crates()).toEqual([['🌊'.repeat(60), [1]]]);
    expect(getLibrary().state.crates[0].id).toMatch(/^[0-9a-f-]{36}$/);
    expect(screen.getByText('Nothing to organise')).toBeOnTheScreen();
  });

  test('the server’s limits are checked before a change is made', async () => {
    change(keep(1), ...range(1, 100).map((i) => crate(`c${i}`)));
    change(...range(1000, 1499).map((id) => add('c1', id)));
    const { unsent } = getLibrary();
    await render(<Organise />);
    await press('c1, 500 tracks');
    expect(screen.getByText(/c1 is full/)).toBeOnTheScreen();
    await press('New crate');
    await name('One more', 'Create and add the song');
    expect(screen.getByText(/at most 100 crates/)).toBeOnTheScreen();
    expect(getLibrary().unsent).toBe(unsent);
  });

  test('it is quiet until play is pressed, and then the next songs play too', async () => {
    change(keep(1), keep(2), crate('a'));
    await render(<Organise />);
    expect(usePlayer).toHaveBeenLastCalledWith('1.mp3', true, false);
    await press('Play');
    expect(mockToggle).toHaveBeenCalledTimes(1);
    await press(/^a/);
    expect(usePlayer).toHaveBeenLastCalledWith('2.mp3', true, true);
  });
});

describe('list view', () => {
  const box = (title: string) => screen.getByRole('checkbox', { name: title });

  test('moves the selected songs into a crate, and undo brings them all back', async () => {
    change(...range(1, 4).map(keep), crate('a'), add('a', 9));
    await render(<Organise />);
    await press('Show all songs as a list');
    await fireEvent.press(box('Song 2'));
    await fireEvent.press(box('Song 4'));
    await press('Move to crate');
    await press('a, 1 track');
    expect(crates()).toEqual([['a', [9, 2, 4]]]);
    expect(inbox()).toEqual([1, 3]);
    await press('Undo');
    expect(crates()).toEqual([['a', [9]]]);
    expect(inbox().sort()).toEqual([1, 2, 3, 4]);
    expect(box('Song 2')).toBeChecked(); // to try again
  });

  test('moves all songs into a new crate', async () => {
    change(...range(1, 3).map(keep));
    await render(<Organise />);
    await press('Show all songs as a list');
    await press('Select all');
    await press('Move to crate');
    await press('New crate');
    await name('Everything', 'Create and move');
    expect(crates()).toEqual([['Everything', [1, 2, 3]]]);
  });

  test('moves nothing when there is not enough room for all', async () => {
    change(keep(1), keep(2), crate('a'), ...range(1000, 1498).map((id) => add('a', id)));
    await render(<Organise />);
    await press('Show all songs as a list');
    await press('Select all');
    await press('Move to crate');
    await press('a, 499 tracks');
    expect(screen.getByText('a only has room for 1 track.')).toBeOnTheScreen();
    expect(inbox()).toEqual([1, 2]);
  });
});

describe('crates', () => {
  test('the first crate is made here', async () => {
    await render(<Crates />);
    expect(screen.getByText('No crates yet')).toBeOnTheScreen();
    await press('New crate');
    await name(' Warm-up ', 'Create crate');
    expect(button('Warm-up, 0 tracks')).toBeOnTheScreen();
  });

  test('a crate is renamed, and its songs can be removed and put back', async () => {
    change(crate('a'), add('a', 1), add('a', 2), add('a', 3));
    mockId = 'a';
    await render(<CratePage />);
    await press('Remove Song 2');
    expect(crates()).toEqual([['a', [1, 3]]]);
    await press('Undo');
    expect(crates()).toEqual([['a', [1, 2, 3]]]);
    await fireEvent(button('Song 3'), 'accessibilityAction', {
      nativeEvent: { actionName: 'remove' },
    });
    await press('Rename');
    expect(screen.getByLabelText('Name').props.value).toBe('a');
    await name('Peak time', 'Save name');
    expect(crates()).toEqual([['Peak time', [1, 2]]]);
  });

  test('a deleted crate comes back with undo in the list', async () => {
    change(crate('a'), add('a', 2), add('a', 1));
    mockId = 'a';
    await render(<CratePage />);
    await press('Delete');
    expect(crates()).toEqual([]);
    expect(mockRouter.dismissTo).toHaveBeenCalledWith('/crates');
    await screen.unmount();
    await render(<Crates />);
    await press('Undo');
    expect(crates()).toEqual([['a', [2, 1]]]);
  });

  test('a song plays only after a tap, and opening it does not start it', async () => {
    change(crate('a'), add('a', 1), add('a', 2));
    mockId = 'a';
    await render(<CratePage />);
    expect(usePlayer).toHaveBeenLastCalledWith(null, true, undefined);
    await press('Play Song 1');
    expect(usePlayer).toHaveBeenLastCalledWith('1.mp3', true, true);
    await press('Play Song 1');
    expect(mockToggle).toHaveBeenCalledTimes(1);
    await press('Song 2');
    expect(usePlayer).toHaveBeenLastCalledWith('2.mp3', true, false);
    expect(screen.getByLabelText('Close')).toBeOnTheScreen();
  });
});
