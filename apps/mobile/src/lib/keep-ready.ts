import { useIsFocused } from 'expo-router';
import { useEffect } from 'react';
import { keepReady } from './media';
import { useLibrary } from './sync';

const RETRY_MS = 30_000;

/** Keeps the previews of these songs on the phone for as long as the app runs. */
export function useKeepReady(screen: string, trackIds: number[]) {
  const { offline } = useLibrary();
  const focused = useIsFocused();
  const ids = trackIds.join(); // a new array with the same songs is not a change

  useEffect(() => {
    const load = () => {
      keepReady(screen, ids === '' ? [] : ids.split(',').map(Number), focused);
    };
    load();
    const timer = setInterval(load, RETRY_MS); // does nothing when everything is there
    return () => clearInterval(timer);
  }, [screen, ids, focused, offline]);
}
