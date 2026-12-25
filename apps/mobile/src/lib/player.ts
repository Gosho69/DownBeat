// The sound of the preview that is on top. There is only this one player, so two songs can never
// play at the same time.
import { setAudioModeAsync, useAudioPlayer } from 'expo-audio';
import { useEffect, useState } from 'react';
import { Easing, useSharedValue, withTiming, type SharedValue } from 'react-native-reanimated';

const UPDATE_MS = 250;

// People keep their iPhone on silent, but here they come to listen. doNotMix pauses the music of
// other apps. When our app goes to the background, expo-audio pauses the sound by itself.
setAudioModeAsync({ playsInSilentMode: true, interruptionMode: 'doNotMix' }).catch(() => {});

export type Player = {
  playing: boolean;
  broken: boolean; // the file can't be played
  position: SharedValue<number>; // seconds, moves smoothly without drawing the screen again
  toggle: () => void;
  jump: (seconds: number) => void;
};

/** Plays a preview by itself for as long as `active` is true, except after the user pressed pause. */
export function usePlayer(uri: string | null, active: boolean): Player {
  const player = useAudioPlayer(uri, { updateInterval: UPDATE_MS });
  const position = useSharedValue(0);
  const [playing, setPlaying] = useState(false);
  const [brokenUri, setBrokenUri] = useState<string | null>(null);
  const [pausedUri, setPausedUri] = useState<string | null>(null); // only this song stays quiet

  useEffect(() => {
    position.set(0);
    const subscription = player.addListener('playbackStatusUpdate', (status) => {
      setPlaying(status.playing);
      // Only ever set: on Android the next update after an error says that there is none.
      if (status.error) setBrokenUri(uri);
      position.set(status.currentTime);
      if (status.playing) {
        // Glide to where the sound will be at the next update.
        const next = status.currentTime + UPDATE_MS / 1000;
        position.set(withTiming(next, { duration: UPDATE_MS, easing: Easing.linear }));
      }
    });
    return () => subscription.remove();
  }, [player, position, uri]);

  const shouldPlay = active && uri !== null && pausedUri !== uri;
  useEffect(() => {
    // It loops: whoever is still deciding after 30 seconds wants to go on listening.
    // eslint-disable-next-line react-hooks/immutability -- expo-audio has no other way to set it
    player.loop = true;
    if (shouldPlay) player.play();
    else player.pause();
  }, [player, shouldPlay]);

  function toggle() {
    setPausedUri(playing ? uri : null);
    if (!playing) player.play(); // also when a phone call has paused it, not the user
  }

  /** Whoever picks a place wants to hear it, also after a pause. */
  function jump(seconds: number) {
    player.seekTo(seconds, 0, 0); // without the zeros an iPhone goes only somewhere near it
    setPausedUri(null);
    player.play();
  }

  const broken = uri !== null && brokenUri === uri;
  return { playing, broken, position, toggle, jump };
}
