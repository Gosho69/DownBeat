import { useEffect, useRef, useState } from 'react';

/**
 * Plays a sound with the browser's own <audio> element. Render that element with `audioProps`.
 * Another `sound` stops the one before and starts from 0. `isLost` says that the sound won't come.
 */
export function usePlayer(sound: Blob | undefined, isLost = false) {
  const audio = useRef<HTMLAudioElement>(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [waiting, setWaiting] = useState(false); // to play as soon as the sound is there
  const [unplayable, setUnplayable] = useState(false);
  // Or it would start by itself when the sound comes after all, perhaps an hour later.
  if (isLost && waiting) setWaiting(false);

  useEffect(() => {
    if (!sound) return;
    const element = audio.current!;
    const url = URL.createObjectURL(sound);
    element.src = url;
    return () => {
      // Without this the old sound would go on until the next one has been downloaded.
      element.removeAttribute('src');
      element.load();
      URL.revokeObjectURL(url);
    };
  }, [sound]);

  useEffect(() => {
    if (!sound || !waiting) return;
    audio.current!.play().catch((error: Error) => {
      // AbortError only means that another sound took its place. Otherwise the browser refused,
      // and the next click on Play tries again.
      if (error.name !== 'AbortError') setWaiting(false);
    });
  }, [sound, waiting]);

  // The element itself reports the time only 4 times a second. The playhead has to run smoothly.
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const follow = () => {
      if (!audio.current) return; // the page was just closed
      setTime(audio.current.currentTime);
      frame = requestAnimationFrame(follow);
    };
    follow();
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  /** Without a sound yet, it starts by itself when the sound is there. */
  const play = () => {
    // Safari plays sound only after a click. A load() during the click lets this element play
    // later too, when the download is done.
    if (!sound) audio.current!.load();
    setWaiting(true);
  };
  const pause = () => {
    setWaiting(false);
    audio.current!.pause();
  };
  /** Back to the start, before another sound. The load() also lets that one play in Safari. */
  const stop = () => {
    setWaiting(false);
    audio.current!.currentTime = 0; // also forgets a place chosen before the sound was there
    setTime(0);
    audio.current!.load();
  };

  return {
    time,
    playing,
    waiting,
    unplayable,
    play,
    pause,
    stop,
    toggle: () => {
      if (!sound) return; // or it would start by itself when the download is done
      if (playing) pause();
      else play();
    },
    seek: (seconds: number) => {
      audio.current!.currentTime = seconds;
      setTime(seconds);
    },
    audioProps: {
      ref: audio,
      onPlay: () => {
        setPlaying(true);
        setWaiting(false);
      },
      onPause: () => setPlaying(false), // also at the end of the song
      onError: () => {
        setPlaying(false);
        setWaiting(false);
        setUnplayable(true);
      },
      // The old sound was taken away. The browser sends no pause event for that.
      onEmptied: () => {
        setTime(0);
        setPlaying(false);
        setUnplayable(false);
      },
    },
  };
}
