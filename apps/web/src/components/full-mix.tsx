'use client';

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { DjSet } from '@downbeat/shared';
import { isMissing } from '@/lib/api';
import { formatTime } from '@/lib/format';
import { fullMixQuery } from '@/lib/queries';
import { fullMixVersion } from '@/lib/sets';
import { Button } from './button';
import { ErrorNote } from './error-note';
import { PauseIcon, PlayIcon, SpinnerIcon } from './icons';
import { usePlayer } from './use-player';

const KEY_STEP_S = 5;

/** The sound of the full mix. It is large, so it is only loaded for Play or Download. */
export function useFullMix(set: DjSet) {
  const client = useQueryClient();
  const version = fullMixVersion(set);
  const [wanted, setWanted] = useState<string | null>(null);
  const query = fullMixQuery(set.id, version);
  const isReady = set.status === 'ready';
  const sound = useQuery({ ...query, enabled: isReady && wanted === version });
  const player = usePlayer(isReady ? sound.data : undefined);
  return {
    sound,
    player,
    want: () => setWanted(version),
    /** The same download as the one for the player, if that is running or done. */
    load: () => client.fetchQuery(query),
  };
}

type Props = {
  ref: React.Ref<HTMLElement>;
  set: DjSet;
  fullMix: ReturnType<typeof useFullMix>;
  onPlay: () => void;
  onMakeAgain: () => void;
};

/** The console with the finished mix: the player, where each song starts, and the download. */
export function FullMix({ ref, set, fullMix, onPlay, onMakeAgain }: Props) {
  const { sound, player, want, load } = fullMix;
  const [downloading, setDownloading] = useState(false);
  const loading = player.waiting && !sound.isError;
  const duration = set.duration_s ?? 0;
  const songs = set.tracks.map(({ track, start_s }) => ({ track, start: start_s ?? 0 }));
  const current = songs.findLast(({ start }) => start <= player.time + 0.01);

  function toggle() {
    if (player.playing || loading) return player.pause();
    onPlay();
    want();
    if (sound.isError) sound.refetch();
    player.play();
  }

  async function download() {
    if (downloading) return;
    setDownloading(true);
    if (sound.isError) player.pause(); // or a Play that failed before would start now
    want();
    try {
      saveFile(await load(), `${set.name}.mp3`);
    } catch {
      // The error is in `sound` too, and shown below.
    }
    setDownloading(false);
  }

  return (
    <section
      ref={ref}
      tabIndex={-1}
      aria-label="Full mix"
      className="rounded-xl border border-console-rule bg-console p-4 sm:p-6"
    >
      <div className="flex flex-wrap items-center gap-x-6 gap-y-4">
        <Button
          kind="primary"
          className="size-14! px-0"
          aria-label={loading ? 'Loading' : player.playing ? 'Pause' : 'Play'}
          disabled={player.unplayable}
          onClick={toggle}
        >
          {loading ? <SpinnerIcon /> : player.playing ? <PauseIcon /> : <PlayIcon />}
        </Button>
        <p className="font-mono text-readout tabular-nums">
          {formatTime(player.time)}
          <span className="text-data text-console-muted"> / {formatTime(duration)}</span>
        </p>
        <Button
          className="w-full sm:ml-auto sm:w-auto"
          aria-disabled={downloading}
          onClick={download}
        >
          {downloading && <SpinnerIcon />}
          {downloading ? 'Loading' : 'Download'}
        </Button>
      </div>
      <Timeline
        songs={songs}
        duration={duration}
        time={player.time}
        onSeek={player.seek}
        onToggle={toggle}
      />
      <ol className="mt-4">
        {songs.map((song) => (
          <li key={song.track.id} className="border-b border-console-rule last:border-0">
            <button
              type="button"
              aria-current={song === current}
              onClick={() => player.seek(song.start)}
              className="flex min-h-11 w-full items-center gap-4 rounded-sm px-3 py-2 text-left -outline-offset-3 hover:bg-console-2 aria-current:bg-tint"
            >
              <span className="w-14 shrink-0 font-mono text-data tabular-nums">
                {formatTime(song.start)}
              </span>
              <span className="min-w-0 truncate font-semibold">{song.track.title}</span>
            </button>
          </li>
        ))}
      </ol>
      {sound.isError && (
        <div className="mt-4">
          <ErrorNote
            message={sound.error.message}
            // A file that is missing on the server has to be made again.
            onRetry={isMissing(sound.error) ? onMakeAgain : () => sound.refetch()}
          />
        </div>
      )}
      {player.unplayable && (
        <div className="mt-4">
          <ErrorNote message="This browser can't play this mix. Download it instead." />
        </div>
      )}
    </section>
  );
}

type TimelineProps = {
  songs: { track: { id: number; title: string }; start: number }[];
  duration: number;
  time: number;
  onSeek: (seconds: number) => void;
  onToggle: () => void;
};

/** A bar for the whole mix, with a line where each song starts. */
function Timeline({ songs, duration, time, onSeek, onToggle }: TimelineProps) {
  const percent = (seconds: number) => `${Math.min(100, (100 * seconds) / duration)}%`;
  const song = songs.findLast(({ start }) => start <= time + 0.01);

  function onKeyDown(event: React.KeyboardEvent) {
    if (event.altKey || event.ctrlKey || event.metaKey) return; // Alt + left is "back"
    // The browser's own step would be a hundredth of a second.
    const step = {
      ArrowLeft: -KEY_STEP_S,
      ArrowDown: -KEY_STEP_S,
      ArrowRight: KEY_STEP_S,
      ArrowUp: KEY_STEP_S,
    }[event.key];
    if (step !== undefined) onSeek(Math.max(0, Math.min(duration, time + step)));
    else if (event.key === ' ') onToggle();
    else return;
    event.preventDefault();
  }

  return (
    <div className="relative mt-5 h-11 rounded-sm has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-light">
      <div className="absolute inset-0 overflow-hidden rounded-sm border border-console-rule bg-console-2">
        <div className="absolute inset-y-0 left-0 bg-main-deep" style={{ width: percent(time) }} />
        {songs.slice(1).map(({ track, start }) => (
          <div
            key={track.id}
            style={{ left: percent(start) }}
            className="absolute inset-y-0 w-px bg-console-muted"
          />
        ))}
      </div>
      <div
        className="absolute -inset-y-1 -ml-0.5 w-1 border-x border-console bg-accent"
        style={{ left: percent(time) }}
      />
      {/* A real slider on top, invisible: clicks, dragging, touch and keys come for free. */}
      <input
        type="range"
        aria-label="Position in the mix"
        aria-valuetext={`${formatTime(time)}${song ? `, ${song.track.title}` : ''}`}
        min={0}
        max={duration}
        step={0.01}
        value={time}
        onChange={(event) => onSeek(event.target.valueAsNumber)}
        onKeyDown={onKeyDown}
        className="seek absolute inset-0 size-full cursor-pointer opacity-0"
      />
    </div>
  );
}

function saveFile(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  // Not at once, or some browsers find nothing to save.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
