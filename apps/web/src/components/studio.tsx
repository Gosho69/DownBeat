'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRouter, useSearchParams } from 'next/navigation';
import { useRef, useState } from 'react';
import type { Track } from '@downbeat/shared';
import { ApiError } from '@/lib/api';
import { deckId, studioUrl } from '@/lib/format';
import { createMix, matchesQuery, trackQuery } from '@/lib/queries';
import { Button } from './button';
import { ErrorNote } from './error-note';
import { MixList } from './mix-list';
import { SearchBox } from './search-box';
import { TrackList, TrackRows } from './track-list';
import type { Choice } from './track-row';
import { TrackStatus } from './track-status';

/** Choose the song that is playing (A) and the song that comes in (B), and ask for the mixes. */
export function Studio() {
  // The songs live in the URL, so they are still there after a reload or going back.
  const params = useSearchParams();
  const a = useDeck(deckId(params.get('a')));
  const b = useDeck(deckId(params.get('b')));
  const bothEmpty = a.empty && b.empty;
  // The deck that the next song goes to. Until the user picks one: A if it is empty, else B.
  const [picked, setPicked] = useState<'a' | 'b' | null>(null);
  const active = picked ?? (a.empty ? 'a' : 'b');
  // The Studio link in the sidebar takes the songs out of the address. That is a new start, so the
  // picked deck is forgotten.
  const hasSongs = params.has('a') || params.has('b');
  const [hadSongs, setHadSongs] = useState(hasSongs);
  if (hasSongs !== hadSongs) {
    setHadSongs(hasSongs);
    if (!hasSongs) setPicked(null);
  }
  const buttonA = useRef<HTMLButtonElement>(null);
  const buttonB = useRef<HTMLButtonElement>(null);

  const router = useRouter();
  const client = useQueryClient();
  // A ref changes at once. make.isPending would still be false for a very quick second click.
  const sending = useRef(false);
  const make = useMutation({
    mutationFn: createMix,
    onError: (_error, songs) => {
      sending.current = false;
      // The API may know something new, like a song that is being analysed again.
      client.invalidateQueries({ queryKey: trackQuery(songs.a).queryKey });
      client.invalidateQueries({ queryKey: trackQuery(songs.b).queryKey });
    },
  });
  const busy = make.isPending || make.isSuccess; // also until the next page is there
  const sameSong = a.id !== null && a.id === b.id;
  const canMake = a.track?.status === 'ready' && b.track?.status === 'ready' && !sameSong;

  function setDecks(a: number | null, b: number | null) {
    if (make.isError) make.reset(); // the message was about the songs before
    window.history.replaceState(null, '', studioUrl(a, b));
  }

  function choose(track: Track) {
    client.setQueryData(trackQuery(track.id).queryKey, track); // so the deck shows it at once
    if (active === 'a') setDecks(track.id, b.id);
    else setDecks(a.id, track.id);

    let next = active;
    if (active === 'a' && b.empty) next = 'b';
    if (active === 'b' && a.empty) next = 'a';
    setPicked(next);
    // Back up to the decks, because the list may belong to the other one now.
    (next === 'a' ? buttonA : buttonB).current!.focus();
  }

  const unread = [a, b].find((deck) => deck.error);

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="font-display text-display-xl font-black tracking-[-0.02em]">Studio</h1>
        <div className="flex gap-3">
          <Button
            disabled={busy || bothEmpty}
            onClick={() => {
              setDecks(b.id, a.id);
              setPicked(null);
            }}
          >
            Swap decks
          </Button>
          <Button
            kind="primary"
            // Not `disabled`, which would throw someone on a keyboard back to the top of the page.
            aria-disabled={busy || !canMake}
            className="aria-disabled:border-rule aria-disabled:bg-rule aria-disabled:text-muted aria-disabled:shadow-none"
            onClick={() => {
              if (sending.current || !canMake) return;
              sending.current = true;
              // onSuccess is here and not above, so that nobody is taken away from another page.
              make.mutate(
                { a: a.id!, b: b.id! },
                { onSuccess: (mix) => router.push(`/studio/${mix.id}`) },
              );
            }}
          >
            {busy ? 'Sending' : 'Make mixes'}
          </Button>
        </div>
      </div>
      {make.isError && hasSongs && (
        <div className="mt-4">
          <ErrorNote
            message={
              isMissing(make.error)
                ? 'One of these songs does not exist any more. Choose another one.'
                : make.error.message
            }
          />
        </div>
      )}

      <section
        aria-label="Decks"
        className="mt-6 rounded-xl border border-console-rule bg-console p-3 sm:p-4"
      >
        <div className="grid gap-3 md:grid-cols-2">
          <DeckButton
            ref={buttonA}
            letter="A"
            deck={a}
            active={active === 'a'}
            onClick={() => setPicked('a')}
          />
          <DeckButton
            ref={buttonB}
            letter="B"
            deck={b}
            active={active === 'b'}
            onClick={() => setPicked('b')}
          />
        </div>
        {sameSong && <p className="mt-3 text-console-muted">Choose two different songs.</p>}
        {unread && (
          <div className="mt-3">
            <ErrorNote message={unread.error!.message} onRetry={unread.refetch} />
          </div>
        )}
      </section>

      <div className="mt-6 flex flex-col gap-6 min-[1400px]:flex-row-reverse min-[1400px]:items-start">
        {/* In one column they come before the songs, or they would be under 50 of them. While
            someone is choosing they are not there, so that the songs stay near the decks. */}
        <div className={bothEmpty ? 'contents' : 'hidden min-[1400px]:contents'}>
          <MixList />
        </div>
        {/* The key gives each deck an empty search box. */}
        <Songs
          key={active}
          letter={active === 'a' ? 'A' : 'B'}
          before={active === 'b' && a.track?.status === 'ready' ? a.track : null}
          choice={{ a: a.id, b: b.id, onChoose: choose }}
        />
      </div>
    </>
  );
}

function isMissing(error: Error | null): boolean {
  return error instanceof ApiError && [404, 422].includes(error.status);
}

/** The song on a deck. An id that doesn't exist is the same as no song. */
function useDeck(id: number | null) {
  const { data, error, refetch } = useQuery({ ...trackQuery(id ?? 0), enabled: id !== null });
  const empty = id === null || isMissing(error);
  return {
    id: empty ? null : id,
    track: empty ? undefined : data,
    empty,
    error: empty || data ? null : error,
    refetch: () => refetch(),
  };
}

type DeckButtonProps = {
  ref: React.Ref<HTMLButtonElement>;
  letter: 'A' | 'B';
  deck: ReturnType<typeof useDeck>;
  active: boolean;
  onClick: () => void;
};

function DeckButton({ ref, letter, deck, active, onClick }: DeckButtonProps) {
  const { track } = deck;
  return (
    <button
      ref={ref}
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className="flex min-h-24 min-w-0 flex-wrap items-center gap-x-4 gap-y-3 rounded-lg border border-console-rule bg-console-2 p-4 text-left hover:border-control-edge aria-pressed:border-main-strong aria-pressed:bg-tint aria-pressed:shadow-[inset_0_0_0_0.5px_var(--main-strong)]"
    >
      <span
        className={`flex size-11 shrink-0 items-center justify-center rounded-md font-display text-readout font-black text-console ${letter === 'A' ? 'bg-main' : 'bg-accent'}`}
      >
        <span className="sr-only">Deck </span>
        {letter}
      </span>
      {/* Where the title would get less than 160 px, the numbers go under it. */}
      <span className="min-w-0 flex-1 basis-40">
        <span className="line-clamp-2 text-title font-semibold break-words">
          {deck.empty ? 'Choose a song' : (track?.title ?? (deck.error ? 'Not loaded' : 'Loading'))}
        </span>
        <span className="block truncate text-console-muted">
          {deck.empty
            ? letter === 'A'
              ? 'The song that is playing'
              : 'The song that comes in'
            : track?.artist}
        </span>
      </span>
      {track?.status === 'ready' && (
        <span className="flex gap-2">
          <Chip value={track.bpm?.toFixed(1)} unit="BPM" />
          <Chip value={track.key_camelot} unit="Key" />
        </span>
      )}
      {track && track.status !== 'ready' && <TrackStatus status={track.status} />}
    </button>
  );
}

function Chip({ value, unit }: { value: string | null | undefined; unit: string }) {
  return (
    <span className="flex items-baseline gap-1.5 rounded-md border border-console-rule bg-console px-2.5 py-1.5">
      <span className="font-mono text-data tabular-nums">{value}</span>
      <span className="text-label text-console-muted">{unit}</span>
    </span>
  );
}

type SongsProps = { letter: 'A' | 'B'; before: Track | null; choice: Choice };

/** The songs for one deck. `before` is the song on deck A when this list is for deck B. */
function Songs({ letter, before, choice }: SongsProps) {
  const [search, setSearch] = useState('');
  const showMatches = before !== null && search === '';
  return (
    <section className="flex w-full min-w-0 flex-1 flex-col gap-4">
      <h2 className="text-title font-semibold">Choose a song for deck {letter}</h2>
      <SearchBox search={search} onSearch={setSearch} />
      {showMatches && <MatchingSongs before={before} choice={choice} />}
      <div>
        <TrackList
          search={search}
          mine={false}
          title={showMatches ? 'All songs' : undefined}
          choice={choice}
        />
      </div>
    </section>
  );
}

function MatchingSongs({ before, choice }: { before: Track; choice: Choice }) {
  const matches = useQuery(matchesQuery(before.id));
  const title = `Goes well with ${before.title}`;
  if (matches.data && matches.data.length > 0) {
    const tracks = matches.data.map((match) => match.track);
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
        <p className="text-muted">No song in the library is close enough yet.</p>
      )}
    </div>
  );
}
