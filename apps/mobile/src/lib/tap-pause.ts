import { useRef } from 'react';

const TAP_PAUSE_MS = 400;

/**
 * The next song is there at once, so the second tap of a double tap would decide about a song that
 * nobody has seen. This says if a tap comes too soon after the one before it.
 */
export function useTapPause(): () => boolean {
  const pause = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  return () => {
    if (pause.current !== undefined) return true; // and doesn't make the pause any longer
    pause.current = setTimeout(() => {
      pause.current = undefined;
    }, TAP_PAUSE_MS);
    return false;
  };
}
