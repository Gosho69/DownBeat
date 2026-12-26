'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { asSentence } from '@/lib/format';
import { readReturn, type Return } from '@/lib/playlists';
import { connectionsQuery, finishConnection } from '@/lib/queries';
import { ConnectionCard } from './connection-card';
import { ErrorNote } from './error-note';
import { SpinnerIcon } from './icons';
import { PlaylistList } from './playlist-list';

/** The page where Spotify and TIDAL are connected, with the playlists of each one. */
export function Connections() {
  const client = useQueryClient();
  const { data: connections, error, refetch } = useQuery(connectionsQuery);
  const finish = useMutation({
    mutationFn: async (result: Return) => {
      if ('problem' in result) throw new Error(result.problem);
      return finishConnection(result);
    },
    // Returned, so that "Connecting" stays until the cards know about it.
    onSuccess: () => client.invalidateQueries({ queryKey: connectionsQuery.queryKey }),
  });
  const { mutate: sendFinish } = finish;

  // Back from the login page of the service. The address is cleaned first: a code works only once,
  // and React runs this twice in development, so the second run has to find nothing.
  useEffect(() => {
    const result = readReturn(window.location.search);
    if (window.location.search) window.history.replaceState(null, '', window.location.pathname);
    if (result) sendFinish(result);
  }, [sendFinish]);

  return (
    <>
      <h1 className="font-display text-display font-black tracking-[-0.02em] sm:text-display-xl">
        Connections
      </h1>
      <div role="status" className="mt-4 empty:hidden">
        {finish.isPending && (
          <p className="flex items-center gap-2 font-semibold">
            <SpinnerIcon className="size-5 text-main" />
            Connecting
          </p>
        )}
      </div>
      {finish.isError && (
        <div className="mt-4">
          <ErrorNote message={asSentence(finish.error.message)} />
        </div>
      )}

      <div className="mt-6">
        {!connections && !error && (
          <div role="status" className="grid gap-4 lg:grid-cols-2">
            <span className="sr-only">Loading connections</span>
            <div className="h-44 rounded-lg border border-card-edge bg-paper" />
            <div className="h-44 rounded-lg border border-card-edge bg-paper" />
          </div>
        )}
        {!connections && error && <ErrorNote message={error.message} onRetry={() => refetch()} />}
        {connections && (
          <ul className="grid gap-4 lg:grid-cols-2">
            {connections.map((connection) => (
              <ConnectionCard
                key={connection.service}
                connection={connection}
                locked={finish.isPending}
              />
            ))}
          </ul>
        )}
      </div>

      {/* One list for each service. Their rules don't allow mixing them. */}
      {connections
        ?.filter(({ available, status }) => available && status === 'on')
        .map(({ service }) => (
          <PlaylistList key={service} service={service} />
        ))}
    </>
  );
}
