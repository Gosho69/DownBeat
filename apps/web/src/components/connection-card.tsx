import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import type { Connection } from '@downbeat/shared';
import { asSentence } from '@/lib/format';
import { SERVICES } from '@/lib/playlists';
import { connectionsQuery, disconnect, playlistsQuery, startConnection } from '@/lib/queries';
import { Button } from './button';
import { ErrorNote } from './error-note';
import { ServiceLogo } from './service-logo';

// Not `disabled`, which would lose the focus of a keyboard.
const BUSY =
  'aria-disabled:border-rule aria-disabled:bg-rule aria-disabled:text-muted aria-disabled:shadow-none';

type Props = {
  connection: Connection;
  locked: boolean; // a connection is being finished
};

/** One service: whether it is connected, and the buttons that change that. */
export function ConnectionCard({ connection, locked }: Props) {
  const { service, available, status, account } = connection;
  const name = SERVICES[service];
  const client = useQueryClient();

  const connect = useMutation({
    mutationFn: () => startConnection(service),
    onSuccess: (url) => window.location.assign(url),
  });
  // With the back button the browser can show this page as it was left, still saying "Connecting".
  const { reset } = connect;
  useEffect(() => {
    window.addEventListener('pageshow', reset);
    return () => window.removeEventListener('pageshow', reset);
  }, [reset]);

  const remove = useMutation({
    mutationFn: () => disconnect(service),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: connectionsQuery.queryKey });
      // Another account can be connected next, so nothing of this one may stay.
      client.removeQueries({ queryKey: playlistsQuery(service).queryKey });
    },
  });

  // "Disconnect" is gone after a click on it, so the focus goes to the button that is left.
  const connectButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (remove.isSuccess) connectButton.current?.focus();
  }, [remove.isSuccess]);

  const connecting = connect.isPending || connect.isSuccess; // until the other page is there
  const connectLabel = connecting ? 'Connecting' : 'Connect';
  const removeLabel = remove.isPending ? 'Disconnecting' : 'Disconnect';
  const busy = locked || connecting || remove.isPending;
  const error = connect.error ?? remove.error;

  function act(event: React.MouseEvent, action: () => void) {
    // "Connect" takes the place of "Disconnect", where the second click of a double-click lands.
    if (busy || event.detail > 1) return;
    connect.reset();
    remove.reset();
    action();
  }

  return (
    <li className="flex flex-col gap-4 rounded-lg border border-card-edge bg-paper p-4 shadow-card sm:p-5">
      <div className="flex items-center gap-4">
        <ServiceLogo service={service} />
        <div className="min-w-0">
          <h2 className="text-title font-semibold">{name}</h2>
          <p role="status" className="break-words text-muted">
            {!available && 'Not set up on this server'}
            {available && status === 'off' && 'Not connected'}
            {available && status === 'expired' && 'The login has expired'}
            {available && status === 'on' && (account ? `Connected as ${account}` : 'Connected')}
          </p>
        </div>
      </div>
      {!available && (
        <p className="text-muted">
          <code className="font-mono break-words text-text">{service.toUpperCase()}_CLIENT_ID</code>{' '}
          is missing in the .env file.
        </p>
      )}
      {available && status === 'off' && (
        <p className="text-muted">
          DownBeat reads your playlists and compares them with your library. It never plays, copies
          or changes anything on {name}.
        </p>
      )}
      {available && status === 'expired' && <p className="text-muted">Your crates are safe.</p>}
      {error && <ErrorNote message={asSentence(error.message)} />}
      {available && (
        <div className="mt-auto flex flex-wrap gap-3">
          {status !== 'on' && (
            <Button
              ref={connectButton}
              aria-label={`${connectLabel} ${name}`}
              aria-disabled={busy}
              onClick={(event) => act(event, connect.mutate)}
              className={BUSY}
            >
              {connectLabel}
            </Button>
          )}
          {status !== 'off' && (
            <Button
              aria-label={`${removeLabel} ${name}`}
              aria-disabled={busy}
              onClick={(event) => act(event, remove.mutate)}
              className={BUSY}
            >
              {removeLabel}
            </Button>
          )}
        </div>
      )}
    </li>
  );
}
