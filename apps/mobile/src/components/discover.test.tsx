import type { Track } from '@downbeat/shared';
import { act, fireEvent, render, renderHook, screen } from '@testing-library/react-native';
import { AccessibilityInfo } from 'react-native';
import Settings from '@/app/(tabs)/crates/settings';
import Discover from '@/app/(tabs)/index';
import { keepReady } from '@/lib/media';
import { usePlayer } from '@/lib/player';
import { setSession } from '@/lib/session';
import { getLibrary, logOut, sync, useSync } from '@/lib/sync';

jest.mock('react-native-gesture-handler', () => ({
  GestureDetector: ({ children }: { children: React.ReactNode }) => children,
  usePanGesture: (gesture: typeof mockGesture & { enabled: boolean }) => {
    if (gesture.enabled) mockGesture = gesture; // of the card on top
  },
}));
jest.mock('react-native-worklets', () =>
  jest.requireActual('react-native-worklets/lib/module/mock'),
);
// The mock of the library itself does not load under Jest. Here every animation is over at once.
jest.mock('react-native-reanimated', () => {
  const { useState } = jest.requireActual<typeof import('react')>('react');
  const { View, Text } = jest.requireActual('react-native');
  return {
    __esModule: true,
    default: { View, Text, createAnimatedComponent: (component: unknown) => component },
    ReduceMotion: {},
    interpolate: () => 0,
    useAnimatedStyle: () => ({}),
    useReducedMotion: () => false,
    useSharedValue: (first: unknown) =>
      useState(() => {
        let value = first;
        return { get: () => value, set: (next: unknown) => void (value = next) };
      })[0],
    withTiming: (value: unknown) => value,
  };
});
jest.mock(
  'react-native-safe-area-context',
  () => jest.requireActual('react-native-safe-area-context/jest/mock').default,
);
jest.mock('expo-router', () => ({
  Link: 'Text',
  useIsFocused: () => mockFocused,
  useFocusEffect: (effect: () => () => void) => {
    mockBlur = effect();
  },
}));
jest.mock('expo-network', () => ({ addNetworkStateListener: () => ({ remove: () => {} }) }));
jest.mock('expo-secure-store', () => ({ getItem: () => null, setItem: () => {} }));
jest.mock('expo-sqlite', () => ({
  openDatabaseSync: () => jest.requireActual('@/lib/test-database').openTestDatabase(),
}));
jest.mock('@/lib/media', () => ({
  keepReady: jest.fn(),
  useMedia: (id: number) => ({ analysis: null, preview: `${id}.mp3`, missing: false }),
}));
jest.mock('@/lib/player', () => ({
  usePlayer: jest.fn(() => ({ playing: true, broken: false, toggle: jest.fn(), jump: jest.fn() })),
}));

type Swipe = { canceled: boolean; translationX: number; velocityX: number };
let mockGesture: { onDeactivate: (swipe: Swipe) => void };
let mockBlur: () => void; // the user opens another tab
let mockFocused = true;
let online: boolean;
const SONGS = Array.from(
  { length: 12 },
  (_, i) => ({ id: i + 1, title: `Song ${i + 1}` }) as Track,
);

const button = (name: string) => screen.getByRole('button', { name });
const press = (name: string) => fireEvent.press(button(name));
const swipe = (translationX: number, velocityX = 0, canceled = false) =>
  act(async () => mockGesture.onDeactivate({ canceled, translationX, velocityX }));
const wait = (ms: number) => act(() => jest.advanceTimersByTimeAsync(ms));
const place = () => screen.getByLabelText(/^Song \d+ of/).props['aria-label'];
const kept = () => getLibrary().state.inbox.map(({ id }) => id);

beforeEach(async () => {
  jest.useFakeTimers({ doNotFake: ['queueMicrotask'] }); // swipes arrive with it
  mockFocused = true;
  online = true;
  jest.spyOn(AccessibilityInfo, 'announceForAccessibility').mockImplementation();
  globalThis.fetch = jest.fn(async (url: string, { method }: RequestInit) => {
    if (!online) throw new TypeError('Network request failed');
    const body = url.includes('/discover') ? SONGS : url.endsWith('/health') ? {} : [];
    const answers = method === undefined || method === 'GET';
    return new Response(answers ? JSON.stringify(body) : null, { status: answers ? 200 : 204 });
  }) as unknown as typeof fetch;
  setSession({
    accessToken: 'a',
    refreshToken: 'r',
    user: { id: 1, email: 'a@b.c', role: 'user' },
  });
  await sync();
  online = false; // so the changes stay visible in the outbox
});

afterEach(() => {
  logOut();
  jest.useRealTimers();
});

test('quick taps decide one card, and only the one that was on top', async () => {
  await render(<Discover />);
  await press('Keep');
  await press('Keep');
  await press('Skip');
  expect(place()).toBe('Song 2 of 12');
  expect(kept()).toEqual([1]);
  await wait(300);
  await press('Keep'); // still too soon, but it doesn't make the pause longer
  await wait(150);
  await press('Keep');
  expect(kept()).toEqual([1, 2]);
});

test('a swipe to the right keeps and a swipe to the left skips', async () => {
  await render(<Discover />);
  await swipe(300);
  expect(kept()).toEqual([1]);
  await swipe(-300);
  expect(place()).toBe('Song 3 of 12');
  expect(kept()).toEqual([1]);
  await swipe(60, 1000); // short but fast
  expect(kept()).toEqual([1, 3]);
});

test('a short, a cancelled or a taken back swipe decides nothing', async () => {
  await render(<Discover />);
  await swipe(60);
  await swipe(300, 0, true);
  await swipe(60, -1000);
  expect(getLibrary().unsent).toBe(0);
});

test('a second swipe of a card that is not on top any more does not count', async () => {
  await render(<Discover />);
  const { onDeactivate } = mockGesture;
  await act(async () => {
    onDeactivate({ canceled: false, translationX: 300, velocityX: 0 });
    onDeactivate({ canceled: false, translationX: -300, velocityX: 0 });
  });
  expect(getLibrary().unsent).toBe(1);
  expect(kept()).toEqual([1]);
});

test('two taps before the screen is drawn again decide once', async () => {
  await render(<Discover />);
  const { onClick } = button('Keep').props;
  await act(async () => {
    onClick({ stopPropagation: () => {}, nativeEvent: {} });
    onClick({ stopPropagation: () => {}, nativeEvent: {} });
  });
  expect(getLibrary().unsent).toBe(1);
});

test('undo brings the card back', async () => {
  await render(<Discover />);
  await press('Keep');
  await press('Undo');
  expect(place()).toBe('Song 1 of 12');
  expect(kept()).toEqual([]);
  expect(screen.queryByText('Undo')).toBeNull();
  expect(AccessibilityInfo.announceForAccessibility).toHaveBeenLastCalledWith('Undone. Song 1');
});

test('on another tab the undo is gone', async () => {
  await render(<Discover />);
  await press('Keep');
  await act(async () => mockBlur());
  expect(screen.queryByText('Undo')).toBeNull();
});

test('a screen reader can keep and skip on the card', async () => {
  await render(<Discover />);
  const action = (actionName: string) => ({ nativeEvent: { actionName } });
  await fireEvent(button('Song 1'), 'accessibilityAction', action('keep'));
  await fireEvent(button('Song 2'), 'accessibilityAction', action('skip'));
  expect(place()).toBe('Song 3 of 12');
  expect(kept()).toEqual([1]);
});

test('only the card on top plays, and only while the tab is open', async () => {
  const { rerender } = await render(<Discover />);
  expect(usePlayer).toHaveBeenLastCalledWith('1.mp3', true);
  await press('Skip');
  expect(usePlayer).toHaveBeenLastCalledWith('2.mp3', true);
  mockFocused = false;
  await rerender(<Discover key="other tab" />);
  expect(usePlayer).toHaveBeenLastCalledWith('2.mp3', false);
});

test('the next ten songs and the last one are kept ready', async () => {
  await render(<Discover />);
  await press('Skip');
  expect(keepReady).toHaveBeenLastCalledWith([2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 1]);
});

test('what failed is tried again after half a minute', async () => {
  await renderHook(useSync);
  await render(<Discover />);
  await press('Keep');
  await wait(0);
  expect(getLibrary()).toMatchObject({ unsent: 1, offline: true });
  online = true;
  jest.mocked(keepReady).mockClear();
  await wait(29_000);
  expect(getLibrary().unsent).toBe(1);
  await wait(1000);
  expect(getLibrary()).toMatchObject({ unsent: 0, offline: false });
  expect(keepReady).toHaveBeenCalled();
});

test('logging out asks only when changes would be lost', async () => {
  await render(<Discover />);
  await press('Keep');
  await screen.unmount();
  await render(<Settings />);
  await press('Log out');
  await wait(0);
  expect(screen.getByText(/1 change is not on the server yet/)).toBeOnTheScreen();
  await press('Stay logged in');
  online = true;
  await press('Log out');
  await wait(0);
  expect(getLibrary().state.deck).toBeNull(); // sent first, then logged out without a question
});

test('a double tap on checking the server does not land on Log out', async () => {
  await render(<Settings />);
  await wait(0);
  globalThis.fetch = jest.fn(() => new Promise<Response>(() => {})); // a slow server
  await press('Check the server again');
  expect(button('Check the server again')).toBeDisabled(); // still there, so nothing moves up
});
