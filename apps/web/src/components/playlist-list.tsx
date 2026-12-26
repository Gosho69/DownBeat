'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import type { Service } from '@downbeat/shared';
import { asSentence } from '@/lib/format';
import { SERVICES, songCount } from '@/lib/playlists';
import { playlistsQuery } from '@/lib/queries';
import { ErrorNote } from './error-note';
import { Numbers } from './numbers';
import { PagedList } from './paged-list';
import { ServiceLink } from './service-link';

/** The playlists of one connected service. */
export function PlaylistList({ service }: { service: Service }) {
  const { data: playlists, error, refetch } = useQuery(playlistsQuery(service));
  const title = `${SERVICES[service]} playlists`;

  return (
    <section className="mt-8">
      <h2 className="mb-3 text-title font-semibold">{title}</h2>
      {!playlists && !error && (
        <div role="status" className="h-51 rounded-lg border border-card-edge bg-paper">
          <span className="sr-only">Loading {title}</span>
        </div>
      )}
      {!playlists && error && (
        <ErrorNote message={asSentence(error.message)} onRetry={() => refetch()} />
      )}
      {playlists?.length === 0 && (
        <p className="text-muted">There are no playlists in this account.</p>
      )}
      {playlists && playlists.length > 0 && (
        <div className="overflow-hidden rounded-lg border border-card-edge bg-paper shadow-card">
          <PagedList items={playlists}>
            {({ id, name, n_songs, url }) => (
              <li
                key={id}
                className="flex items-center border-b border-rule pr-1 last:border-0 hover:bg-raised sm:pr-2"
              >
                <Link
                  href={`/connections/${service}/${encodeURIComponent(id)}`}
                  prefetch={false}
                  className="flex min-h-17 min-w-0 flex-1 flex-col justify-center gap-x-6 py-3 pl-4 -outline-offset-3 sm:flex-row sm:items-center sm:justify-start sm:pl-5"
                >
                  <span className="min-w-0 truncate text-title font-semibold sm:flex-1">
                    {name}
                  </span>
                  <span className="shrink-0 text-muted">
                    {n_songs !== null && <Numbers text={songCount(n_songs)} />}
                  </span>
                </Link>
                <ServiceLink service={service} url={url} name={name} />
              </li>
            )}
          </PagedList>
        </div>
      )}
    </section>
  );
}
