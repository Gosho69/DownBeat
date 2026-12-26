'use client';

import { useMutation, useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import type { PlaylistSongs, Service } from '@downbeat/shared';
import { ApiError } from '@/lib/api';
import { asSentence } from '@/lib/format';
import {
  crateName,
  firstTicks,
  groupSongs,
  MAX_CRATE_NAME,
  SERVICES,
  songCount,
  tickedTracks,
  toggled,
} from '@/lib/playlists';
import { createCrate, playlistsQuery, playlistSongsQuery } from '@/lib/queries';
import { Button, buttonStyle } from './button';
import { ErrorNote } from './error-note';
import { Field } from './field';
import { ArrowLeftIcon, SpinnerIcon } from './icons';
import { Numbers } from './numbers';
import { PlaylistSongGroups } from './playlist-songs';
import { ServiceLogo } from './service-logo';

/** One playlist of a service, compared with the library. */
export function PlaylistPage({ service, id }: { service: Service; id: string }) {
  const {
    data: playlists,
    isError: noNames,
    refetch: refetchNames,
  } = useQuery(playlistsQuery(service));
  const { data, error, refetch } = useQuery(playlistSongsQuery(service, id));
  const name = playlists?.find((playlist) => playlist.id === id)?.name || 'Playlist';
  const status = error instanceof ApiError ? error.status : 0;
  const expired = status === 409;
  const refused = status >= 400 && status < 500; // the same request gets the same answer again

  function tryAgain() {
    refetch();
    if (noNames) refetchNames();
  }

  return (
    <>
      <title>{`${name} - DownBeat`}</title>
      <Link
        href="/connections"
        className="-ml-1 inline-flex h-11 items-center gap-2 rounded-md px-1 font-medium text-muted hover:text-text"
      >
        <ArrowLeftIcon />
        Connections
      </Link>
      <div className="mt-2 flex items-start gap-4">
        <ServiceLogo service={service} />
        <div className="min-w-0">
          <h1 className="font-display text-display font-black tracking-[-0.02em] break-words sm:text-display-xl">
            {name}
          </h1>
          <p className="mt-1 text-muted">{SERVICES[service]} playlist</p>
        </div>
      </div>

      {!data && !error && (
        <p
          role="status"
          className="mt-6 flex min-h-51 items-center justify-center gap-3 rounded-lg border border-card-edge bg-paper p-4 text-muted"
        >
          <SpinnerIcon className="size-5 text-main" />
          Comparing the songs with your library
        </p>
      )}
      {!data && error && (
        <div className="mt-6 flex flex-col items-start gap-4">
          <ErrorNote message={asSentence(error.message)} onRetry={refused ? undefined : tryAgain} />
          {expired && (
            <Link href="/connections" className={buttonStyle('primary')}>
              Go to Connections
            </Link>
          )}
        </div>
      )}
      {data?.songs.length === 0 && (
        <p className="mt-6 text-title text-muted">This playlist has no songs.</p>
      )}
      {data && data.songs.length > 0 && (
        <Review service={service} playlist={data} suggestedName={crateName(name)} />
      )}
    </>
  );
}

type ReviewProps = { service: Service; playlist: PlaylistSongs; suggestedName: string };

/** The matches, which of them the user wants, and the form that makes a crate of those. */
function Review({ service, playlist, suggestedName }: ReviewProps) {
  const { songs, cut_off } = playlist;
  const groups = groupSongs(songs);
  const [ticks, setTicks] = useState(() => firstTicks(songs));
  const [typedName, setTypedName] = useState<string | null>(null);
  const name = typedName ?? suggestedName; // the playlist's name can arrive after its songs
  const trackIds = tickedTracks(songs, ticks);

  // A ref changes at once. save.isPending would still be false for a very quick second click.
  const sending = useRef(false);
  const save = useMutation({
    mutationFn: createCrate,
    onError: () => {
      sending.current = false;
    },
  });

  // The form is gone after saving, so the focus goes to the message in its place.
  const message = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (save.isSuccess) message.current!.focus();
  }, [save.isSuccess]);

  function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (sending.current) return;
    sending.current = true;
    save.mutate({ name: name.trim(), track_ids: trackIds });
  }

  const canSave = groups.found.length + groups.check.length > 0;
  return (
    <>
      <p className="mt-6 text-title">
        <Numbers
          text={`${groups.found.length} of ${songCount(songs.length)} ${groups.found.length === 1 ? 'is' : 'are'} in your library.`}
        />
      </p>
      {cut_off && (
        <p className="mt-1 text-muted">
          <Numbers text={`Only the first ${songs.length} songs of a playlist are read.`} />
        </p>
      )}

      {canSave && (
        <div className="mt-6 rounded-lg border border-card-edge bg-paper p-4 shadow-card sm:p-5">
          {save.isSuccess ? (
            <p ref={message} tabIndex={-1} role="status" className="break-words">
              <span className="font-semibold text-success">
                Saved as the crate &quot;{save.data.name}&quot;.
              </span>{' '}
              Your crates are in Dig, the phone app.
            </p>
          ) : (
            <form onSubmit={onSubmit} className="flex flex-col gap-4 sm:flex-row sm:items-end">
              <div className="min-w-0 flex-1">
                <Field
                  id="crate-name"
                  label="Name of the crate"
                  value={name}
                  maxLength={MAX_CRATE_NAME}
                  autoComplete="off"
                  onChange={(event) => setTypedName(event.target.value)}
                />
              </div>
              <Button
                type="submit"
                kind="primary"
                disabled={trackIds.length === 0 || !name.trim()}
                aria-disabled={save.isPending} // `disabled` would lose the focus of a keyboard
              >
                {save.isPending ? (
                  <>
                    <SpinnerIcon />
                    Saving
                  </>
                ) : (
                  <span>
                    <Numbers text={`Save ${songCount(trackIds.length)} as a crate`} />
                  </span>
                )}
              </Button>
            </form>
          )}
          {save.isError && (
            <div className="mt-4">
              <ErrorNote message={asSentence(save.error.message)} />
            </div>
          )}
        </div>
      )}

      <PlaylistSongGroups
        service={service}
        groups={groups}
        ticks={ticks}
        locked={save.isPending || save.isSuccess}
        onToggle={(place) => setTicks((before) => toggled(before, place))}
      />
    </>
  );
}
