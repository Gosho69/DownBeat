'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useRef } from 'react';
import type { DjSetSummary } from '@downbeat/shared';
import { formatTime } from '@/lib/format';
import { createSet, setQuery, setsQuery } from '@/lib/queries';
import { Button } from './button';
import { ErrorNote } from './error-note';
import { TrackStatus } from './track-status';

/** The page with all sets of the user. */
export function SetList() {
  const { data: sets, error, refetch } = useQuery(setsQuery);
  const router = useRouter();
  const client = useQueryClient();
  // A ref changes at once. create.isPending would still be false for a very quick second click.
  const sending = useRef(false);
  const create = useMutation({
    mutationFn: createSet,
    networkMode: 'always', // offline it fails at once, instead of waiting without a word
    onSuccess: (set) => client.setQueryData(setQuery(set.id).queryKey, set),
    onError: () => {
      sending.current = false;
    },
  });

  function addSet() {
    if (sending.current) return;
    sending.current = true;
    // Passed here and not above, so that nobody is taken away from another page.
    create.mutate(undefined, { onSuccess: (set) => router.push(`/sets/${set.id}`) });
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="font-display text-display-xl font-black tracking-[-0.02em]">Sets</h1>
        <Button
          kind="primary"
          aria-disabled={create.isPending || create.isSuccess} // until the next page is there
          onClick={addSet}
        >
          New set
        </Button>
      </div>
      {create.isError && (
        <div className="mt-4">
          <ErrorNote message={create.error.message} />
        </div>
      )}
      <div className="mt-6">
        {!sets && !error && (
          <div role="status" className="h-51 rounded-lg border border-card-edge bg-paper">
            <span className="sr-only">Loading sets</span>
          </div>
        )}
        {!sets && error && <ErrorNote message={error.message} onRetry={() => refetch()} />}
        {sets?.length === 0 && (
          <p className="py-10 text-title text-muted">
            No sets yet. A set is a few songs mixed into one long mix.
          </p>
        )}
        {sets && sets.length > 0 && (
          <ul className="overflow-hidden rounded-lg border border-card-edge bg-paper shadow-card">
            {sets.map((set) => (
              <SetRow key={set.id} set={set} />
            ))}
          </ul>
        )}
      </div>
    </>
  );
}

function SetRow({ set }: { set: DjSetSummary }) {
  return (
    <li className="border-b border-rule last:border-0">
      <Link
        href={`/sets/${set.id}`}
        prefetch={false}
        className="flex min-h-17 flex-wrap items-center gap-x-6 gap-y-1 px-4 py-3 -outline-offset-3 hover:bg-raised sm:flex-nowrap sm:px-5"
      >
        <span className="w-full min-w-0 truncate text-title font-semibold sm:w-auto sm:flex-1">
          {set.name}
        </span>
        <span className="text-muted">
          <span className="font-mono text-data tabular-nums">{set.n_tracks}</span>{' '}
          {set.n_tracks === 1 ? 'song' : 'songs'}
        </span>
        {set.duration_s !== null && (
          <span className="font-mono text-data tabular-nums">
            <span className="sr-only">Length </span>
            {formatTime(set.duration_s)}
          </span>
        )}
        <span className="ml-auto flex sm:ml-0 sm:w-24 sm:justify-end">
          {set.status === 'draft' && <span className="text-muted">Draft</span>}
          {set.status === 'ready' && <span className="font-semibold text-success">Exported</span>}
          <TrackStatus status={set.status} />
        </span>
      </Link>
    </li>
  );
}
