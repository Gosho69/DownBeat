import type { Track } from '@downbeat/shared';
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { Component, createContext, useContext } from 'react';
import { AccessibilityInfo, Alert } from 'react-native';
import Discover from '@/app/(tabs)/index';
import CratePage from '@/app/(tabs)/crates/[id]';
import Crates from '@/app/(tabs)/crates/index';
import Organise from '@/app/(tabs)/organise';
import type { Action } from '@/lib/actions';
import { keepReady } from '@/lib/media';
import { usePlayer } from '@/lib/player';
import { setSession } from '@/lib/session';
import { act as change, getLibrary, logOut, sync } from '@/lib/sync';

let mockId = '';
const mockFocus = createContext(true); // is this tab the open one?
const mockUseContext = useContext;
const mockRouter = { navigate: jest.fn(), dismissTo: jest.fn() };
jest.mock('expo-router', () => ({
  Link: 'Text',
  useIsFocused: () => mockUseContext(mockFocus),
  useFocusEffect: (effect: () => void) => {
    const { useEffect } = jest.requireActual<typeof import('react')>('react');
    const focused = mockUseContext(mockFocus);
    useEffect(() => (focused ? effect() : undefined), [effect, focused]);
  },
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
  jest.spyOn(AccessibilityInfo, 'announceForAccessibility').mockImplementation();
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
    await name('\u200B', 'Create and add the song'); // invisible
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
    change(keep(1), ...range(1, 50).map((i) => crate(`c${i}`)));
    change(...range(1000, 1199).map((id) => add('c1', id)));
    const { unsent } = getLibrary();
    await render(<Organise />);
    await press('c1, 200 tracks');
    expect(screen.getByText(/c1 is full/)).toBeOnTheScreen();
    expect(AccessibilityInfo.announceForAccessibility).toHaveBeenLastCalledWith(
      expect.stringContaining('c1 is full'),
    );
    await press('New crate');
    await name('One more', 'Create and add the song');
    expect(screen.getByText(/at most 50 crates/)).toBeOnTheScreen();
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

test('the tiles stay where they are while a card flies to a crate that is now full', async () => {
  const house = (id: number): Track => ({ ...song(id), genre: 'house', bpm: 120 });
  change(crate('a'), crate('b'));
  change(
    ...range(100, 298).map((id): Action => ({
      type: 'addToCrate',
      crateId: 'b',
      track: house(id),
    })),
  );
  change({ type: 'keep', track: house(1) }, keep(2));
  await render(<Organise />);
  const names = () =>
    screen
      .getAllByRole('button', { name: /^[ab],/ })
      .map((tile) => tile.props.accessibilityLabel[0]);
  expect(names()).toEqual(['b', 'a']);
  await press(/^b/);
  expect(names()).toEqual(['b', 'a']);
  await pause();
  expect(names()).toEqual(['a', 'b']);
});

describe('when a sync takes the song away', () => {
  const skip = (id: number): Action => ({ type: 'skip', track: song(id) }); // as from another phone

  test('the new crate does not get the next song instead', async () => {
    change(keep(1), keep(2));
    await render(<Organise />);
    await press('New crate');
    await act(async () => void change(skip(1)));
    await name('Warm-up', 'Create and add the song');
    expect(crates()).toEqual([]);
    expect(inbox()).toEqual([2]);
    expect(screen.getByText('Song 1 isn’t waiting any more')).toBeOnTheScreen();
  });

  test('its sheet closes, and stays closed when the song is back', async () => {
    change(keep(1), keep(2));
    await render(<Organise />);
    await press('Song 1');
    expect(screen.getByLabelText('Close')).toBeOnTheScreen();
    await act(async () => void change(skip(1)));
    expect(screen.queryByLabelText('Close')).toBeNull();
    await act(async () => void change(keep(1), skip(2)));
    expect(button('Song 1')).toBeOnTheScreen();
    expect(screen.queryByLabelText('Close')).toBeNull();
  });

  test('in the list too', async () => {
    change(keep(1));
    await render(<Organise />);
    await press('Show all songs as a list');
    await press('Select all');
    await press('Move to crate');
    await act(async () => void change(skip(1)));
    await act(async () => void change(keep(1)));
    expect(screen.queryByLabelText('Close')).toBeNull();
  });

  test('and in a crate, where it does not play again by itself either', async () => {
    change(crate('a'), add('a', 1), add('a', 2));
    mockId = 'a';
    await render(<CratePage />);
    await press('Play Song 1');
    await press('Song 1');
    expect(screen.getByLabelText('Close')).toBeOnTheScreen();
    await act(async () => void change({ type: 'removeFromCrate', crateId: 'a', trackId: 1 }));
    await act(async () => void change(add('a', 1)));
    expect(screen.queryByLabelText('Close')).toBeNull();
    expect(usePlayer).toHaveBeenLastCalledWith(null, true, undefined);
  });
});

describe('the tabs together', () => {
  const Focus = mockFocus.Provider;

  test('only the open one plays, also when the others stay alive behind it', async () => {
    change(keep(1), crate('a'), add('a', 2));
    mockId = 'a';
    const tabs = (open: number) => (
      <>
        {[Discover, Organise, CratePage].map((Page, i) => (
          <Focus key={i} value={i === open}>
            <Page />
          </Focus>
        ))}
      </>
    );
    const { rerender } = await render(tabs(0));
    for (const open of [1, 2, 0]) {
      jest.mocked(usePlayer).mockClear();
      await rerender(tabs(open));
      const mayPlay = jest
        .mocked(usePlayer)
        .mock.calls.slice(-3)
        .map(([, active]) => active);
      expect(mayPlay).toEqual([0, 1, 2].map((i) => i === open));
    }
  });

  test('Organise keeps the current song, the next ones up to 30 and the last filed one', async () => {
    change(...range(1, 40).map(keep), crate('a'));
    await render(<Organise />);
    expect(keepReady).toHaveBeenLastCalledWith('Organise', range(1, 30), true);
    await press('Later');
    expect(keepReady).toHaveBeenLastCalledWith('Organise', range(2, 31), true);
    await pause();
    await press(/^a/);
    expect(keepReady).toHaveBeenLastCalledWith('Organise', [...range(3, 32), 2], true);
  });

  test('a crate keeps the songs around the rows on the screen, and the chosen one', async () => {
    change(crate('a'), ...range(1, 100).map((id) => add('a', id)));
    mockId = 'a';
    await render(<CratePage />);
    expect(keepReady).toHaveBeenLastCalledWith('Crate', range(1, 20), true);
    await press('Play Song 3');
    await fireEvent(screen.getByText('Song 1'), 'viewableItemsChanged', {
      viewableItems: [{ index: 47 }],
    });
    const near = [3, ...range(41, 60), ...range(31, 40)];
    expect(keepReady).toHaveBeenLastCalledWith('Crate', near, true);
  });

  test('undo is gone after a visit to another tab', async () => {
    change(keep(1), keep(2), crate('a'));
    const organise = (open: boolean) => (
      <Focus value={open}>
        <Organise />
      </Focus>
    );
    const { rerender } = await render(organise(true));
    await press(/^a/);
    expect(button('Undo')).toBeOnTheScreen();
    await rerender(organise(false));
    await rerender(organise(true));
    expect(screen.queryByText('Undo')).toBeNull();
    expect(crates()).toEqual([['a', [1]]]);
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

  test('says that 201 songs are too many for a new crate, and keeps the name', async () => {
    change(...range(1, 201).map(keep));
    await render(<Organise />);
    await press('Show all songs as a list');
    await press('Select all');
    await press('Move to crate');
    await press('New crate');
    await name('Everything', 'Create and move');
    expect(
      screen.getByText('A crate holds at most 200 tracks. You selected 201.'),
    ).toBeOnTheScreen();
    expect(screen.getByLabelText('Name').props.value).toBe('Everything');
    expect(crates()).toEqual([]);
  });

  test('moves nothing when there is not enough room for all', async () => {
    change(keep(1), keep(2), crate('a'), ...range(1000, 1198).map((id) => add('a', id)));
    await render(<Organise />);
    await press('Show all songs as a list');
    await press('Select all');
    await press('Move to crate');
    await press('a, 199 tracks');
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
    expect(screen.getByText('Warm-up created')).toBeOnTheScreen(); // it can be below the screen
  });

  test('two quick taps on save make one crate', async () => {
    await render(<Crates />);
    await press('New crate');
    await fireEvent.changeText(screen.getByLabelText('Name'), 'Warm-up');
    const { onClick } = button('Create crate').props;
    const event = { stopPropagation: () => {}, nativeEvent: {} };
    await act(async () => {
      onClick(event);
      onClick(event);
    });
    expect(crates()).toEqual([['Warm-up', []]]);
  });

  test('a double tap on undo at the limit brings the crate back without an error', async () => {
    change(...range(1, 49).map((i) => crate(`c${i}`)), crate('a'));
    mockId = 'a';
    await render(<CratePage />);
    await press('Delete');
    await screen.unmount();
    await render(<Crates />);
    const { onClick } = button('Undo').props;
    await act(async () => {
      onClick();
      onClick();
    });
    expect(crates()).toHaveLength(50);
    expect(screen.queryByText(/at most 50 crates/)).toBeNull();
  });

  test('undo of a delete checks the limit again', async () => {
    change(crate('a'), add('a', 1));
    mockId = 'a';
    await render(<CratePage />);
    await press('Delete');
    await screen.unmount();
    await render(<Crates />);
    await act(async () => void change(...range(1, 50).map((i) => crate(`c${i}`))));
    await press('Undo');
    expect(screen.getByText(/at most 50 crates/)).toBeOnTheScreen();
    expect(crates()).toHaveLength(50);
  });

  test('a crate that filled up meanwhile does not take a removed song back', async () => {
    change(crate('a'), add('a', 1));
    mockId = 'a';
    await render(<CratePage />);
    await press('Remove Song 1');
    await act(async () => void change(...range(1000, 1199).map((id) => add('a', id))));
    await press('Undo');
    expect(screen.getByText(/a is full/)).toBeOnTheScreen();
  });

  test('when the phone is full, the page does not say that the crate was deleted', async () => {
    change(crate('a'), add('a', 1));
    mockId = 'a';
    await render(<CratePage />);
    jest.spyOn(console, 'error').mockImplementationOnce(() => {});
    jest.spyOn(Alert, 'alert').mockImplementationOnce(() => {});
    jest.spyOn(JSON, 'stringify').mockImplementationOnce(() => {
      throw new Error('database or disk is full');
    });
    await press('Delete');
    expect(Alert.alert).toHaveBeenCalledTimes(1);
    expect(mockRouter.dismissTo).not.toHaveBeenCalled();
    expect(crates()).toEqual([['a', [1]]]);
  });

  test('a crate is renamed, and its songs can be removed and come back', async () => {
    change(crate('a'), add('a', 1), add('a', 2), add('a', 3));
    mockId = 'a';
    await render(<CratePage />);
    await press('Remove Song 2');
    await press('Remove Song 3'); // the second tap of a double tap
    expect(crates()).toEqual([['a', [1, 3]]]);
    await pause();
    await press('Undo');
    expect(crates()).toEqual([['a', [1, 3, 2]]]); // a song is always added at the end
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
    const { onClick } = button('Undo').props; // twice, before the screen is drawn again
    await act(async () => {
      onClick();
      onClick();
    });
    expect(crates()).toEqual([['a', [2, 1]]]);
    expect(screen.getByText('a is back')).toBeOnTheScreen();
    // A late request to delete the old crate must not hit this one.
    expect(getLibrary().state.crates[0].id).not.toBe('a');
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
