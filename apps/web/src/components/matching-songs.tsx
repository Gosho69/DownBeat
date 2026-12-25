'use client';

import { useQuery } from '@tanstack/react-query';
import type { Track } from '@downbeat/shared';
import { matchesQuery } from '@/lib/queries';
import { ErrorNote } from './error-note';
import { TrackRows } from './track-list';
import type { Choice } from './track-row';

type Props = { before: Track; choice: Choice; leaveOut?: Track[] };

/** The songs that go well after `before`, the best first. */
export function MatchingSongs({ before, choice, leaveOut = [] }: Props) {
  const matches = useQuery(matchesQuery(before.id));
  const title = `Goes well with ${before.title}`;
  const tracks = matches.data
    ?.map((match) => match.track)
    .filter((track) => !leaveOut.some(({ id }) => id === track.id));
  if (tracks && tracks.length > 0) {
    return <TrackRows tracks={tracks} title={title} choice={choice} />;
  }
  return (
    <div className="rounded-lg border border-card-edge bg-paper p-4 shadow-card sm:px-5">
      <h3 className="mb-2 text-title font-semibold break-words">{title}</h3>
      {matches.isPending && <p className="text-muted">Comparing with the library</p>}
      {matches.isError && (
        <ErrorNote message={matches.error.message} onRetry={() => matches.refetch()} />
      )}
      {matches.isSuccess && (
        <p className="text-muted">
          {matches.data.length > 0
            ? 'The closest songs are in the set already.'
            : 'No song in the library is close enough yet.'}
        </p>
      )}
    </div>
  );
}
