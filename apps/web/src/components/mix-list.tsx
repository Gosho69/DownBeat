'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';
import { mixesQuery } from '@/lib/queries';
import { ErrorNote } from './error-note';
import { TrackStatus } from './track-status';

const FIRST = 3; // so that the songs to choose from stay near on a phone

/** The user's last mixes. Nothing at all when there are none. */
export function MixList() {
  const { data: mixes, error, refetch } = useQuery(mixesQuery);
  const [all, setAll] = useState(false);
  if (!mixes && !error) return null;
  if (mixes?.length === 0) return null;

  return (
    <section className="w-full shrink-0 overflow-hidden rounded-lg border border-card-edge bg-paper shadow-card min-[1400px]:w-80">
      <div className="flex h-14 items-center justify-between border-b border-rule pr-2 pl-5">
        <h2 className="text-title font-semibold">Your mixes</h2>
        {mixes && mixes.length > FIRST && (
          <button
            type="button"
            aria-expanded={all}
            onClick={() => setAll(!all)}
            className="h-11 rounded-md px-3 font-semibold text-main-strong hover:text-main-strong-hover"
          >
            {all ? 'Show less' : 'Show more'}
          </button>
        )}
      </div>
      {!mixes && error && (
        <div className="p-5">
          <ErrorNote message={error.message} onRetry={() => refetch()} />
        </div>
      )}
      <ul>
        {mixes?.slice(0, all ? undefined : FIRST).map((mix) => (
          <li key={mix.id} className="border-b border-rule last:border-0">
            <Link
              href={`/studio/${mix.id}`}
              prefetch={false}
              className="flex min-h-15 items-center justify-between gap-4 px-5 py-2 -outline-offset-3 hover:bg-raised"
            >
              <span className="min-w-0 font-medium">
                <span className="block truncate">{mix.a.title}</span>{' '}
                <span className="block truncate">to {mix.b.title}</span>
              </span>
              <TrackStatus status={mix.status} />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
