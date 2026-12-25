'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import type { Track } from '@downbeat/shared';
import { ApiError } from '@/lib/api';
import { asSentence, GENRE_NAMES, licenceName, studioUrl } from '@/lib/format';
import { trackQuery } from '@/lib/queries';
import { buttonStyle } from './button';
import { Deck } from './deck';
import { ErrorNote } from './error-note';
import { ArrowLeftIcon } from './icons';
import { Matches } from './matches';
import { TrackStatus } from './track-status';

export function TrackPage({ id }: { id: number }) {
  const { data: track, error, refetch } = useQuery(trackQuery(id));

  return (
    <>
      <title>{`${track?.title ?? 'Song'} - DownBeat`}</title>
      <Link
        href="/library"
        className="-ml-1 inline-flex h-11 items-center gap-2 rounded-md px-1 font-medium text-muted hover:text-text"
      >
        <ArrowLeftIcon />
        Library
      </Link>
      {track ? (
        <Content track={track} />
      ) : (
        <div className="mt-4">{error && <LoadError error={error} onRetry={() => refetch()} />}</div>
      )}
    </>
  );
}

function LoadError({ error, onRetry }: { error: Error; onRetry: () => void }) {
  // 422: the address has something else than a number, like /tracks/abc.
  if (error instanceof ApiError && [404, 422].includes(error.status)) {
    return <h1 className="font-display text-display font-extrabold">This song does not exist</h1>;
  }
  return <ErrorNote message={error.message} onRetry={onRetry} />;
}

function Content({ track }: { track: Track }) {
  return (
    <>
      <div className="mt-2 flex flex-col items-start justify-between gap-4 sm:flex-row">
        <div className="min-w-0 max-w-full">
          <h1 className="font-display text-display font-black tracking-[-0.02em] break-words sm:text-display-xl">
            {track.title}
          </h1>
          <p className="mt-2 flex flex-wrap gap-x-4 text-title text-muted">
            {track.artist && <span className="min-w-0 break-words text-text">{track.artist}</span>}
            {track.genre && <span>{GENRE_NAMES[track.genre]}</span>}
            {track.license && (
              <a href={track.license} className="underline underline-offset-4 hover:text-text">
                {licenceName(track.license)}
              </a>
            )}
          </p>
        </div>
        {track.status === 'ready' && (
          <Link href={studioUrl(track.id, null)} className={buttonStyle('secondary')}>
            Mix this song
          </Link>
        )}
      </div>
      <div className="mt-6">
        {track.status === 'ready' ? (
          <Deck trackId={track.id} aside={<Matches trackId={track.id} />} />
        ) : (
          <div className="rounded-lg border border-card-edge bg-paper p-5 text-title shadow-card">
            <TrackStatus status={track.status} />
            <p className="mt-2 break-words text-muted">
              {track.status === 'failed'
                ? `${asSentence(track.error ?? 'The analysis failed')} Upload it again to have another try.`
                : 'The song opens here as soon as it is analysed.'}
            </p>
          </div>
        )}
      </div>
    </>
  );
}
