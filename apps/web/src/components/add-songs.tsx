'use client';

import { useState } from 'react';
import type { Track } from '@downbeat/shared';
import { MAX_SONGS } from '@/lib/sets';
import { MatchingSongs } from './matching-songs';
import { Numbers } from './numbers';
import { SearchBox } from './search-box';
import { TrackList } from './track-list';

type Props = { songs: Track[]; onAdd: (song: Track) => void };

/** The songs that can go to the end of the set. */
export function AddSongs({ songs, onAdd }: Props) {
  const [search, setSearch] = useState('');
  const last = songs.at(-1);
  const showMatches = last?.status === 'ready' && search === '';
  const choice = {
    label: (track: Track) => (songs.some(({ id }) => id === track.id) ? 'In the set' : null),
    onChoose: onAdd,
  };
  return (
    <section aria-labelledby="add-songs" className="flex min-w-0 flex-col gap-4">
      <h2 id="add-songs" tabIndex={-1} className="text-title font-semibold">
        Add songs
      </h2>
      {songs.length >= MAX_SONGS ? (
        <p className="text-muted">
          <Numbers text={`A set can have ${MAX_SONGS} songs. Remove one to add another.`} />
        </p>
      ) : (
        <>
          <SearchBox search={search} onSearch={setSearch} />
          {showMatches && <MatchingSongs before={last} choice={choice} leaveOut={songs} />}
          <div>
            <TrackList
              search={search}
              mine={false}
              title={showMatches ? 'All songs' : undefined}
              choice={choice}
            />
          </div>
        </>
      )}
    </section>
  );
}
