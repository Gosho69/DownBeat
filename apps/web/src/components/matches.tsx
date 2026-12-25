'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { studioUrl } from '@/lib/format';
import { matchesQuery } from '@/lib/queries';
import { buttonStyle } from './button';
import { ErrorNote } from './error-note';

/** Songs to play after this one, the best first. */
export function Matches({ trackId }: { trackId: number }) {
  const matches = useQuery(matchesQuery(trackId));
  return (
    <section className="overflow-hidden rounded-lg border border-card-edge bg-paper shadow-card">
      <h2 className="flex h-14 items-center border-b border-rule px-5 text-title font-semibold">
        Goes well with
      </h2>
      {matches.isPending && <p className="p-5 text-muted">Comparing with the library</p>}
      {matches.isError && (
        <div className="p-5">
          <ErrorNote message={matches.error.message} onRetry={() => matches.refetch()} />
        </div>
      )}
      {matches.data?.length === 0 && (
        <p className="p-5 text-muted">No song in the library is close enough yet.</p>
      )}
      <ol>
        {matches.data?.map(({ track }) => (
          <li key={track.id} className="flex items-center border-b border-rule pr-3 last:border-0">
            <Link
              href={`/tracks/${track.id}`}
              prefetch={false}
              className="flex min-h-17 min-w-0 flex-1 items-center gap-x-4 py-2 pr-3 pl-5 -outline-offset-3 hover:bg-raised"
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate text-title font-semibold">{track.title}</span>
                {track.artist && <span className="block truncate text-muted">{track.artist}</span>}
              </span>
              {/* Under each other on a phone, to leave room for the title. */}
              <span className="flex flex-col text-right font-mono text-data tabular-nums sm:flex-row sm:gap-x-4">
                <span className="sm:w-15">
                  <span className="sr-only">BPM </span>
                  {track.bpm?.toFixed(1)}
                </span>
                <span className="sm:w-10">
                  <span className="sr-only">Key </span>
                  {track.key_camelot}
                </span>
              </span>
            </Link>
            <Link
              href={studioUrl(trackId, track.id)}
              prefetch={false}
              aria-label={`Mix with ${track.title}`}
              className={buttonStyle('secondary')}
            >
              Mix
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}
