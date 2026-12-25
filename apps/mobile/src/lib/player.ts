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

/**
 * Plays a preview, but only while `active` is true. `autoplay` says if it starts by itself. What the
 * user pressed counts more, until the next song.
 */
export function usePlayer(uri: string | null, active: boolean, autoplay = true): Player {
  const player = useAudioPlayer(uri, { updateInterval: UPDATE_MS });
  const position = useSharedValue(0);
  const [playing, setPlaying] = useState(false);
  const [brokenUri, setBrokenUri] = useState<string | null>(null);
  const [pressed, setPressed] = useState<{ uri: string | null; play: boolean } | null>(null);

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

  const wanted = pressed?.uri === uri ? pressed.play : autoplay;
  const shouldPlay = active && uri !== null && wanted;
  useEffect(() => {
    // It loops: whoever is still deciding after 30 seconds wants to go on listening.
    // eslint-disable-next-line react-hooks/immutability -- expo-audio has no other way to set it
    player.loop = true;
    if (shouldPlay) player.play();
    else player.pause();
  }, [player, shouldPlay]);

  function toggle() {
    setPressed({ uri, play: !playing });
    if (!playing) player.play(); // also when a phone call has paused it, not the user
  }

  /** Whoever picks a place wants to hear it, also after a pause. */
  function jump(seconds: number) {
    player.seekTo(seconds, 0, 0); // without the zeros an iPhone goes only somewhere near it
    setPressed({ uri, play: true });
    player.play();
  }

  const broken = uri !== null && brokenUri === uri;
  return { playing, broken, position, toggle, jump };
}
