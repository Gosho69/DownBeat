import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import type { Transition } from '@downbeat/shared';
import { mixSoundQuery } from '@/lib/queries';
import { usePlayer } from './use-player';

/** The preview of one transition: which mix, and which of its options. */
export type Preview = { mixId: number; number: number };

/** Plays the previews of a set, one at a time. Render an <audio> with `audioProps`. */
export function usePreview(transitions: Transition[]) {
  const [picked, setPicked] = useState<Preview | null>(null);
  // A transition that is gone, or that has another option now, takes its sound along.
  const isThere = transitions.some(
    ({ mix_id, choice }) => mix_id === picked?.mixId && choice === picked?.number,
  );
  const sound = useQuery({
    ...mixSoundQuery(picked?.mixId ?? 0, picked?.number ?? 0),
    enabled: isThere,
  });
  const player = usePlayer(isThere ? sound.data : undefined);
  const loading = isThere && player.waiting && !sound.isError;

  function toggle(next: Preview) {
    const isSame = isThere && next.mixId === picked?.mixId;
    if (isSame && (player.playing || loading)) return player.pause();
    if (!isSame) {
      player.stop();
      setPicked(next);
    } else if (sound.isError) {
      sound.refetch();
    }
    player.play();
  }

  return {
    mixId: isThere ? picked!.mixId : null, // the transition that was played last
    playing: player.playing,
    loading,
    unplayable: player.unplayable,
    error: sound.error,
    toggle,
    pause: player.pause,
    audioProps: player.audioProps,
  };
}
