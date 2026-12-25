'use client';

import { useInfiniteQuery } from '@tanstack/react-query';
import type { Track } from '@downbeat/shared';
import { tracksQuery } from '@/lib/queries';
import { Button } from './button';
import { ErrorNote } from './error-note';
import { TrackRow, TrackRowHeader, type Choice } from './track-row';

type Props = { search: string; mine: boolean; title?: string; choice?: Choice };

/** The songs that match the search, 50 at a time. */
export function TrackList({ search, mine, title, choice }: Props) {
  const tracks = useInfiniteQuery(tracksQuery(search, mine));
  // By id, because a song added since the first page pushes its last song onto the next page too.
  const rows = [...new Map(tracks.data?.pages.flat().map((track) => [track.id, track])).values()];

  return (
    <>
      {tracks.isPending && <ListSkeleton />}
      {tracks.isError && rows.length === 0 && (
        <ErrorNote message={tracks.error.message} onRetry={() => tracks.refetch()} />
      )}
      {tracks.isSuccess && rows.length === 0 && (
        <p className="py-10 text-title break-words text-muted">
          {search
            ? `Nothing found for "${search}".`
            : 'No songs yet. Upload one to see its beats, key and sections.'}
        </p>
      )}
      {rows.length > 0 && <TrackRows tracks={rows} title={title} choice={choice} />}
      {rows.length > 0 && tracks.isError && (
        <div className="mt-4">
          <ErrorNote message={tracks.error.message} />
        </div>
      )}
      {tracks.hasNextPage && (
        <div className="mt-6 flex justify-center">
          <Button onClick={() => tracks.fetchNextPage()} aria-disabled={tracks.isFetchingNextPage}>
            {tracks.isFetchingNextPage ? 'Loading' : 'Show more'}
          </Button>
        </div>
      )}
    </>
  );
}

type RowsProps = { tracks: Track[]; title?: string; choice?: Choice };

export function TrackRows({ tracks, title, choice }: RowsProps) {
  return (
    <div className="overflow-hidden rounded-lg border border-card-edge bg-paper shadow-card">
      {title && (
        <h3 className="border-b border-rule px-4 py-4 text-title font-semibold break-words sm:px-5">
          {title}
        </h3>
      )}
      <TrackRowHeader />
      <ul>
        {tracks.map((track) => (
          <TrackRow key={track.id} track={track} choice={choice} />
        ))}
      </ul>
    </div>
  );
}

function ListSkeleton() {
  return (
    <div role="status" className="rounded-lg border border-card-edge bg-paper">
      <span className="sr-only">Loading songs</span>
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <div key={i} className="flex h-17 items-center border-b border-rule px-5 last:border-0">
          <div className="h-4 w-48 rounded-sm bg-raised" />
        </div>
      ))}
    </div>
  );
}
