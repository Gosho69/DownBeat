import { act, renderHook } from '@testing-library/react-native';
import { usePlayer } from './player';

type Status = { playing: boolean; currentTime: number; error: string | null };

/** The player of one file, like expo-audio makes it. */
const mockNewPlayer = () => {
  const listeners = new Set<(status: Status) => void>();
  const player = {
    loop: false,
    playing: false,
    play: () => void (player.playing = true),
    pause: () => void (player.playing = false),
    seekTo: jest.fn(),
    addListener: (_: string, listener: (status: Status) => void) => {
      listeners.add(listener);
      return { remove: () => listeners.delete(listener) };
    },
    /** What the phone reports a few times per second. */
    report: (error: string | null = null) =>
      listeners.forEach((tell) => tell({ playing: player.playing, currentTime: 0, error })),
  };
  return player;
};

let mockPlayer: ReturnType<typeof mockNewPlayer>; // of the newest file
jest.mock('expo-audio', () => ({
  setAudioModeAsync: async () => {},
  useAudioPlayer: (uri: string | null) => {
    const { useMemo } = jest.requireActual<typeof import('react')>('react');
    mockPlayer = useMemo(mockNewPlayer, [uri]);
    return mockPlayer;
  },
}));
jest.mock('react-native-reanimated', () => {
  const position = { set: () => {} };
  return { Easing: {}, withTiming: () => 0, useSharedValue: () => position };
});

type Props = { uri: string; active: boolean };
const start = () =>
  renderHook(({ uri, active }: Props) => usePlayer(uri, active), {
    initialProps: { uri: 'a.mp3', active: true },
  });
const report = (error?: string) => act(async () => mockPlayer.report(error));

test('a preview plays by itself in a loop, and stops when the user leaves', async () => {
  const { rerender } = await start();
  expect(mockPlayer).toMatchObject({ playing: true, loop: true });
  await rerender({ uri: 'a.mp3', active: false });
  expect(mockPlayer.playing).toBe(false);
  await rerender({ uri: 'a.mp3', active: true });
  expect(mockPlayer.playing).toBe(true);
});

test('a pause counts for this song only', async () => {
  const { result, rerender } = await start();
  await report();
  await act(async () => result.current.toggle());
  await rerender({ uri: 'a.mp3', active: false });
  await rerender({ uri: 'a.mp3', active: true });
  expect(mockPlayer.playing).toBe(false);
  await rerender({ uri: 'b.mp3', active: true });
  expect(mockPlayer.playing).toBe(true);
});

test('a jump goes exactly there and plays, also after a pause', async () => {
  const { result } = await start();
  await report();
  await act(async () => result.current.toggle());
  await act(async () => result.current.jump(12.5));
  expect(mockPlayer.seekTo).toHaveBeenCalledWith(12.5, 0, 0);
  expect(mockPlayer.playing).toBe(true);
});

test('a broken file stays broken when the next update has no error, as on Android', async () => {
  const { result, rerender } = await start();
  await report('Source error');
  await report();
  expect(result.current.broken).toBe(true);
  await rerender({ uri: 'b.mp3', active: true });
  expect(result.current.broken).toBe(false);
});
