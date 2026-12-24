import { useEffect, useRef, useState } from 'react';

/** Plays one song with the browser's own <audio> element. Render that element with `audioProps`. */
export function usePlayer(sound: Blob | undefined) {
  const audio = useRef<HTMLAudioElement>(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [unplayable, setUnplayable] = useState(false);

  useEffect(() => {
    if (!sound) return;
    const url = URL.createObjectURL(sound);
    audio.current!.src = url;
    return () => URL.revokeObjectURL(url);
  }, [sound]);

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

  return {
    time,
    playing,
    unplayable,
    toggle: () => {
      if (!sound) return; // or it would start by itself when the download is done
      if (playing) audio.current!.pause();
      else audio.current!.play().catch(() => {}); // onError below tells what went wrong
    },
    seek: (seconds: number) => {
      audio.current!.currentTime = seconds;
      setTime(seconds);
    },
    audioProps: {
      ref: audio,
      onPlay: () => setPlaying(true),
      onPause: () => setPlaying(false), // also at the end of the song
      onError: () => {
        setPlaying(false);
        setUnplayable(true);
      },
    },
  };
}
