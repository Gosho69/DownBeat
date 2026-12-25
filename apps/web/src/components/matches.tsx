'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { matchesQuery } from '@/lib/queries';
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
          <li key={track.id} className="border-b border-rule last:border-0">
            <Link
              href={`/tracks/${track.id}`}
              prefetch={false}
              className="grid min-h-17 grid-cols-[minmax(0,1fr)_3.75rem_2.5rem] items-center gap-x-4 px-5 py-2 -outline-offset-3 hover:bg-raised"
            >
              <span className="min-w-0">
                <span className="block truncate text-title font-semibold">{track.title}</span>
                {track.artist && <span className="block truncate text-muted">{track.artist}</span>}
              </span>
              <span className="text-right font-mono text-data tabular-nums">
                <span className="sr-only">BPM </span>
                {track.bpm?.toFixed(1)}
              </span>
              <span className="text-right font-mono text-data">
                <span className="sr-only">Key </span>
                {track.key_camelot}
              </span>
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}
