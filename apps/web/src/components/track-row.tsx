'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import type { Track } from '@downbeat/shared';
import { asSentence, formatTime } from '@/lib/format';
import { isUnfinished, trackQuery } from '@/lib/queries';
import { RowWaveform } from './row-waveform';
import { TrackStatus } from './track-status';

/** In the studio and in a set, a click chooses the song instead of opening its page. */
export type Choice = {
  label: (track: Track) => string | null; // for a song that is chosen already, like "On deck A"
  onChoose: (track: Track) => void;
};

const COLUMNS =
  'grid grid-cols-[minmax(0,1fr)_3.75rem_2.5rem] items-center gap-x-4 px-4 sm:px-5 ' +
  'md:grid-cols-[minmax(0,1fr)_minmax(0,15rem)_3.75rem_2.5rem_3rem] md:gap-x-6';

const TITLE = 'block truncate text-title font-semibold outline-none after:absolute after:inset-0';

export function TrackRowHeader() {
  return (
    <div
      aria-hidden="true"
      className={`${COLUMNS} h-11 border-b border-rule bg-paper-2 text-label font-semibold text-muted`}
    >
      <span>Song</span>
      <span className="hidden md:block" />
      <span className="text-right">BPM</span>
      <span className="text-right">Key</span>
      <span className="hidden text-right md:block">Time</span>
    </div>
  );
}

export function TrackRow({ track: listed, choice }: { track: Track; choice?: Choice }) {
  // The list is read once. Only a song that is not finished is asked about again.
  // Starting from the listed song keeps the questions going when the first one gets no answer.
  const { data } = useQuery({
    ...trackQuery(listed.id),
    enabled: isUnfinished(listed),
    initialData: listed,
  });
  const track = isUnfinished(listed) ? data : listed;
  const chosen = choice?.label(track);

  return (
    <li
      className={`${COLUMNS} relative min-h-17 border-b border-rule py-2 last:border-0 ${chosen ? 'bg-tint' : 'hover:bg-raised has-disabled:hover:bg-transparent'} has-focus-visible:outline-3 has-focus-visible:-outline-offset-3 has-focus-visible:outline-light`}
    >
      <div className="min-w-0">
        {/* The link or button covers the whole row. */}
        {choice ? (
          <button
            type="button"
            disabled={track.status !== 'ready'}
            aria-disabled={Boolean(chosen)} // `disabled` would lose the focus of a keyboard
            onClick={(event) => {
              // The second click of a double-click would choose a song from the next deck's list,
              // which is there by then. Two clicks on different rows are not a double-click.
              if (event.detail < 2 && !chosen) choice.onChoose(track);
            }}
            className={`${TITLE} w-full text-left`}
          >
            {track.title}
          </button>
        ) : (
          <Link href={`/tracks/${track.id}`} prefetch={false} className={TITLE}>
            {track.title}
          </Link>
        )}
        {track.status === 'failed' ? (
          <p className="line-clamp-2 break-words text-danger">
            {track.error && asSentence(track.error)}
          </p>
        ) : (
          (chosen || track.artist) && (
            <p className="truncate text-muted">
              {chosen && <span className="font-semibold text-main-strong">{chosen} </span>}
              {track.artist}
            </p>
          )
        )}
      </div>
      {track.status === 'ready' ? (
        <>
          <div className="hidden h-10 md:block">
            <RowWaveform trackId={track.id} />
          </div>
          <Number label="BPM">{track.bpm?.toFixed(1)}</Number>
          <Number label="Key">{track.key_camelot}</Number>
          <Number label="Time" className="hidden text-muted md:block">
            {track.duration_s !== null && formatTime(track.duration_s)}
          </Number>
        </>
      ) : (
        <div className="col-span-2 justify-self-end md:col-span-4">
          <TrackStatus status={track.status} />
        </div>
      )}
    </li>
  );
}

type NumberProps = { label: string; className?: string; children: React.ReactNode };

function Number({ label, className = '', children }: NumberProps) {
  return (
    <span className={`text-right font-mono text-data tabular-nums ${className}`}>
      <span className="sr-only">{label} </span>
      {children}
    </span>
  );
}
