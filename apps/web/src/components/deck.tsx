'use client';

import { useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import type { Analysis } from '@downbeat/shared';
import { formatTime } from '@/lib/format';
import { analysisQuery, bandsQuery, soundQuery } from '@/lib/queries';
import { bandsFromBars } from '@/lib/waveform';
import { Button } from './button';
import { ErrorNote } from './error-note';
import { AlertIcon, PauseIcon, PlayIcon, SpinnerIcon } from './icons';
import { SectionList } from './section-list';
import { TrackWaveform } from './track-waveform';
import { usePlayer } from './use-player';

/** The analysed song: the player with its waveform, and the sections to jump to. */
export function Deck({ trackId, aside }: { trackId: number; aside: React.ReactNode }) {
  const { data: analysis, error, refetch } = useQuery(analysisQuery(trackId));
  if (error) return <ErrorNote message={error.message} onRetry={() => refetch()} />;
  if (!analysis) return <div className="h-88 rounded-xl border border-console-rule bg-console" />;
  return <LoadedDeck trackId={trackId} analysis={analysis} aside={aside} />;
}

type Props = { trackId: number; analysis: Analysis; aside: React.ReactNode };

function LoadedDeck({ trackId, analysis, aside }: Props) {
  const sound = useQuery(soundQuery(trackId));
  const player = usePlayer(sound.data);
  // The levels per bar are there at once. The finer picture takes over when it is measured, or
  // never, if this browser can't read the format.
  const { data: measured } = useQuery(bandsQuery(trackId, sound.data));
  const coarse = useMemo(
    () => bandsFromBars(analysis.bars, analysis.bar_levels, analysis.duration_s, 600),
    [analysis],
  );

  return (
    <>
      <section
        aria-label="Player"
        className="rounded-xl border border-console-rule bg-console p-4 sm:p-6"
      >
        <audio {...player.audioProps} />
        <div className="mb-6 flex flex-wrap items-center gap-x-8 gap-y-5">
          <div className="flex items-center gap-4">
            <Button
              kind="primary"
              className="size-14! px-0"
              aria-label={sound.isPending ? 'Loading' : player.playing ? 'Pause' : 'Play'}
              disabled={!sound.data || player.unplayable}
              onClick={player.toggle}
            >
              {sound.isPending ? <SpinnerIcon /> : player.playing ? <PauseIcon /> : <PlayIcon />}
            </Button>
            <p className="font-mono text-readout tabular-nums">
              {formatTime(player.time)}
              <span className="text-data text-console-muted">
                {' / '}
                {formatTime(analysis.duration_s)}
              </span>
            </p>
          </div>
          <dl className="flex flex-wrap gap-x-8 gap-y-3 sm:ml-auto">
            <Readout label="Tempo" value={analysis.bpm.toFixed(1)} unit="BPM" />
            <Readout label="Key" value={analysis.camelot} unit={analysis.key} />
            {analysis.lufs !== null && (
              <Readout label="Loudness" value={analysis.lufs.toFixed(1)} unit="LUFS" />
            )}
          </dl>
        </div>
        <TrackWaveform
          analysis={analysis}
          bands={measured ?? coarse}
          time={player.time}
          onSeek={player.seek}
          onToggle={player.toggle}
        />
        <Notes analysis={analysis} />
        {sound.isError && (
          <div className="mt-4">
            <ErrorNote message={sound.error.message} onRetry={() => sound.refetch()} />
          </div>
        )}
        {player.unplayable && (
          <div className="mt-4">
            <ErrorNote message="This browser can't play this file format. MP3 works everywhere." />
          </div>
        )}
      </section>
      <div className="mt-6 grid items-start gap-6 lg:grid-cols-2">
        <SectionList sections={analysis.sections} time={player.time} onJump={player.seek} />
        {aside}
      </div>
    </>
  );
}

function Readout({ label, value, unit }: { label: string; value: string; unit: string }) {
  return (
    <div>
      <dt className="sr-only">{label}</dt>
      <dd className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:gap-1.5">
        <span className="font-mono text-readout tabular-nums">{value}</span>
        <span className="text-console-muted">{unit}</span>
      </dd>
    </div>
  );
}

const MIN_AGREEMENT = 0.7; // as in backend/src/downbeat/analysis/__init__.py

/** What the analysis is not sure about. */
function Notes({ analysis }: { analysis: Analysis }) {
  const notes = [];
  if (!analysis.steady_tempo) notes.push('The tempo drifts, so this song is harder to mix.');
  if (analysis.downbeat_agreement < MIN_AGREEMENT) {
    notes.push('The start of each bar is a guess.');
  }
  return notes.map((note) => (
    <p key={note} className="mt-3 flex items-start gap-2 text-warning">
      <AlertIcon />
      {note}
    </p>
  ));
}
