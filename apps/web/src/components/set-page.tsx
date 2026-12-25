'use client';

import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import type { DjSet, DjSetSummary, Track } from '@downbeat/shared';
import { isMissing } from '@/lib/api';
import { asSentence } from '@/lib/format';
import {
  deleteSet,
  exportSet,
  makeTransitions,
  mixSoundQuery,
  renameSet,
  saveChoice,
  saveSongs,
  setQuery,
  setsQuery,
} from '@/lib/queries';
import { createSetEdits, setEditKey } from '@/lib/set-edits';
import {
  isLocked,
  mainAction,
  MAX_SONGS,
  moveSong,
  songsOf,
  withChoice,
  withQueuedTransitions,
  withSongs,
} from '@/lib/sets';
import { AddSongs } from './add-songs';
import { Button } from './button';
import { ErrorNote } from './error-note';
import { FullMix, useFullMix } from './full-mix';
import { AlertIcon, ArrowLeftIcon, SpinnerIcon } from './icons';
import { Numbers } from './numbers';
import { SetSongs } from './set-songs';
import { DeleteButton, SetTitle } from './set-title';
import { usePlayer } from './use-player';

export function SetPage({ id }: { id: number }) {
  const router = useRouter();
  const client = useQueryClient();
  const saving = useIsMutating({ mutationKey: setEditKey(id) }) > 0;
  const remove = useMutation({
    mutationFn: () => deleteSet(id),
    scope: { id: `set-${id}` }, // after the changes that are still on their way
    onSuccess: () => {
      client.setQueryData<DjSetSummary[]>(setsQuery.queryKey, (sets) =>
        sets?.filter((set) => set.id !== id),
      );
      // Someone who comes back to this address asks the server again.
      client.invalidateQueries({ queryKey: setQuery(id).queryKey, refetchType: 'none' });
    },
  });
  const removed = remove.isPending || remove.isSuccess;
  // Not while a change is on its way: the answer would not have it yet.
  const { data, error, refetch } = useQuery({ ...setQuery(id), enabled: !saving && !removed });
  const set = isMissing(error) ? undefined : data;

  return (
    <>
      <title>{`${set ? set.name : 'Set'} - DownBeat`}</title>
      <Link
        href="/sets"
        className="-ml-1 inline-flex h-11 items-center gap-2 rounded-md px-1 font-medium text-muted hover:text-text"
      >
        <ArrowLeftIcon />
        Sets
      </Link>
      {remove.isError && (
        <div className="mt-2">
          <ErrorNote message={remove.error.message} />
        </div>
      )}
      {set && (
        <SetView
          set={set}
          onDelete={() => {
            if (removed) return;
            // Passed here and not above, so that nobody is taken away from another page.
            remove.mutate(undefined, { onSuccess: () => router.push('/sets') });
          }}
        />
      )}
      {!set && isMissing(error) && (
        <h1 className="mt-6 font-display text-display font-extrabold">This set does not exist</h1>
      )}
      {!set && error && !isMissing(error) && (
        <div className="mt-6">
          <ErrorNote message={error.message} onRetry={() => refetch()} />
        </div>
      )}
      {!set && !error && (
        <div role="status" className="mt-6 h-120 rounded-lg border border-card-edge bg-paper">
          <span className="sr-only">Loading the set</span>
        </div>
      )}
    </>
  );
}

function placeOf(song: Track, songs: Track[]): number {
  return songs.findIndex(({ id }) => id === song.id);
}

/** True when the focused button has left the page. */
function hasLostFocus(): boolean {
  return document.activeElement === document.body;
}

/** The preview of one transition: which mix, and which of its options. */
export type Preview = { mixId: number; number: number };

function SetView({ set, onDelete }: { set: DjSet; onDelete: () => void }) {
  const client = useQueryClient();
  const [error, setError] = useState<Error | null>(null);
  const [undo, setUndo] = useState<{ title: string; songs: Track[] } | null>(null);
  const [edit] = useState(() =>
    createSetEdits(client, set.id, (error) => {
      setError(error);
      setUndo(null); // only the last change can be undone, and only if it was saved
    }),
  );
  const [message, setMessage] = useState(''); // for screen readers: what a click changed
  const locked = isLocked(set);
  const action = mainAction(set);

  // Two players, so that the full mix keeps its place. Starting one pauses the other.
  const fullMix = useFullMix(set);
  const [preview, setPreview] = useState<Preview | null>(null);
  // A transition that is gone, or that has another option now, takes its sound along.
  const isThere = set.transitions.some(
    ({ mix_id, choice }) => mix_id === preview?.mixId && choice === preview?.number,
  );
  const previewSound = useQuery({
    ...mixSoundQuery(preview?.mixId ?? 0, preview?.number ?? 0),
    enabled: isThere,
  });
  const previewPlayer = usePlayer(isThere ? previewSound.data : undefined);
  const previewLoading = isThere && previewPlayer.waiting && !previewSound.isError;

  function togglePreview(next: Preview) {
    const isSame = isThere && next.mixId === preview?.mixId;
    if (isSame && (previewPlayer.playing || previewLoading)) return previewPlayer.pause();
    fullMix.player.pause();
    if (!isSame) {
      previewPlayer.stop();
      setPreview(next);
    } else if (previewSound.isError) {
      previewSound.refetch();
    }
    previewPlayer.play();
  }

  // What to focus when the page has the new songs and the button that was clicked is gone.
  const focusNext = useRef<string | null>(null);
  useEffect(() => {
    if (focusNext.current && hasLostFocus()) {
      document.getElementById(focusNext.current)?.focus({ preventScroll: true });
    }
    focusNext.current = null;
  }, [set.tracks]);

  // The button goes away when the full mix is ready. Someone who waited on it gets the player.
  const mixPanel = useRef<HTMLElement>(null);
  const wasLocked = useRef(locked);
  useEffect(() => {
    if (wasLocked.current && !locked && hasLostFocus()) mixPanel.current?.focus();
    wasLocked.current = locked;
  }, [locked]);

  /** The newest songs. Those of the last render may miss a very quick click. */
  const newest = () => songsOf(client.getQueryData(setQuery(set.id).queryKey) ?? set);

  function changeSongs(songs: Track[]) {
    edit(
      (before) => withSongs(before, songs),
      () => saveSongs(set.id, songs),
    );
  }

  function move(song: Track, step: -1 | 1) {
    const before = newest();
    const songs = moveSong(before, song.id, step);
    if (songs === before) return; // it is at the end already
    changeSongs(songs);
    setMessage(`${song.title} is now song ${placeOf(song, songs) + 1} of ${songs.length}`);
  }

  function add(song: Track) {
    const before = newest();
    if (before.length >= MAX_SONGS || placeOf(song, before) !== -1) return;
    const songs = [...before, song];
    changeSongs(songs);
    setMessage(`${song.title} is now song ${songs.length}`);
    focusNext.current = 'add-songs';
  }

  function removeSong(song: Track) {
    const before = newest();
    const songs = before.filter(({ id }) => id !== song.id);
    changeSongs(songs);
    setUndo({ title: song.title, songs: before });
    setMessage(`${song.title} is removed`);
    const index = Math.min(placeOf(song, before), songs.length - 1);
    focusNext.current = songs.length ? `remove-${songs[index].id}` : 'add-songs';
  }

  function runAction() {
    if (action?.does === 'transitions') {
      edit(withQueuedTransitions, () => makeTransitions(set.id));
    }
    if (action?.does === 'export') makeFullMix();
  }

  function makeFullMix() {
    edit(
      (before) => ({ ...before, status: 'queued', error: null }),
      () => exportSet(set.id),
    );
  }

  return (
    <>
      <audio {...previewPlayer.audioProps} />
      <audio {...fullMix.player.audioProps} />
      <p role="status" className="sr-only">
        {message}
      </p>
      {/* Always here, because screen readers only announce changes inside an element they know. */}
      <p role="status" className="sr-only">
        {action?.working && action.label}
        {set.status === 'ready' && 'The full mix is ready'}
      </p>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-4 lg:flex-nowrap">
        <SetTitle
          name={set.name}
          onRename={(name) =>
            edit(
              (before) => ({ ...before, name }),
              () => renameSet(set.id, name),
            )
          }
        >
          <DeleteButton disabled={locked} onDelete={onDelete} />
        </SetTitle>
        {action && (
          <Button
            kind="primary"
            // Not `disabled`, which would throw someone on a keyboard back to the top of the page.
            aria-disabled={!action.does}
            onClick={runAction}
            className="aria-disabled:border-rule aria-disabled:bg-rule aria-disabled:text-muted aria-disabled:shadow-none"
          >
            {action.working && <SpinnerIcon />}
            <span>
              <Numbers text={action.label} />
            </span>
          </Button>
        )}
      </div>

      <div className="mt-4 space-y-4 empty:hidden">
        {error && <ErrorNote message={asSentence(error.message)} />}
        {set.status === 'failed' && (
          <ErrorNote message={asSentence(set.error ?? 'The full mix failed')} />
        )}
        {set.problem && (
          <p className="flex items-start gap-2 text-warning">
            <AlertIcon />
            {asSentence(set.problem)}
          </p>
        )}
        {locked && (
          <p className="text-muted">
            You can change the songs and transitions again when the full mix is done.
          </p>
        )}
      </div>

      <div className="mt-6 flex flex-col gap-6">
        {set.status === 'ready' && (
          <FullMix
            ref={mixPanel}
            set={set}
            fullMix={fullMix}
            onPlay={previewPlayer.pause}
            onMakeAgain={makeFullMix}
          />
        )}
        {set.tracks.length > 0 && (
          <SetSongs
            set={set}
            locked={locked}
            preview={
              isThere && preview
                ? {
                    ...preview,
                    playing: previewPlayer.playing,
                    loading: previewLoading,
                    unplayable: previewPlayer.unplayable,
                    error: previewSound.error,
                  }
                : null
            }
            onMove={move}
            onRemove={removeSong}
            onChoose={(index, number) =>
              edit(
                (before) => withChoice(before, index, number),
                () => saveChoice(set.id, index, number),
              )
            }
            onTogglePreview={togglePreview}
          />
        )}
        {undo && (
          <p className="-mt-3 flex flex-wrap items-center gap-x-2 text-muted">
            <span className="min-w-0 break-words">{undo.title} is removed.</span>
            <button
              type="button"
              disabled={locked}
              onClick={() => {
                changeSongs(undo.songs);
                setMessage(`${undo.title} is back`);
                focusNext.current = 'set-songs';
              }}
              className="h-11 rounded-md px-3 font-semibold text-accent-text disabled:text-control-edge"
            >
              Undo
            </button>
          </p>
        )}
        {!locked && <AddSongs songs={songsOf(set)} onAdd={add} />}
      </div>
    </>
  );
}
