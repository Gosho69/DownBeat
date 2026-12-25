'use client';

import { useInfiniteQuery } from '@tanstack/react-query';
import { useSearchParams } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { withFilter } from '@/lib/format';
import { tracksQuery } from '@/lib/queries';
import { Button } from './button';
import { ErrorNote } from './error-note';
import { INPUT } from './field';
import { SearchIcon } from './icons';
import { TrackRow, TrackRowHeader } from './track-row';
import { UploadPanel } from './upload-panel';
import { useUpload } from './upload-provider';

const TYPING_PAUSE_MS = 300;

export function Library() {
  // The search lives in the URL, so it is still there after opening a song and going back.
  const params = useSearchParams();
  const search = params.get('q') ?? '';
  const mine = params.get('mine') === '1';
  const tracks = useInfiniteQuery(tracksQuery(search, mine));
  // By id, because a song added since the first page pushes its last song onto the next page too.
  const rows = [...new Map(tracks.data?.pages.flat().map((track) => [track.id, track])).values()];

  const { upload, stop } = useUpload();
  const [open, setOpen] = useState(false);
  // Also open when you come back to this page while a song is uploading or after it failed.
  const sending = upload.status === 'sending';
  const panelOpen = open || sending || upload.status === 'failed';

  // The form, the progress and the closed panel replace each other. Without this, someone on a
  // keyboard would be sent back to the top of the page each time.
  const toggle = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!sending) return;
    const button = toggle.current!;
    panel.current!.focus();
    return () => {
      if (document.activeElement === document.body) button.focus();
    };
  }, [sending]);

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="font-display text-display-xl font-black tracking-[-0.02em]">Library</h1>
        <Button
          ref={toggle}
          kind={panelOpen ? 'secondary' : 'primary'}
          aria-expanded={panelOpen}
          disabled={sending}
          onClick={() => {
            stop(); // clears the message of the last upload
            setOpen(!panelOpen);
          }}
        >
          {panelOpen ? 'Close' : 'Upload a song'}
        </Button>
      </div>

      {panelOpen && (
        <div ref={panel} tabIndex={-1} className="mt-6 rounded-lg">
          <UploadPanel onDone={() => setOpen(false)} />
        </div>
      )}
      <p role="status" className={upload.status === 'done' ? 'mt-4 text-success' : 'sr-only'}>
        {upload.status === 'done' && `${upload.name} is uploaded.`}
      </p>

      <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:items-center">
        <SearchBox search={search} />
        <Filter mine={mine} />
      </div>

      <div className="mt-4">
        {tracks.isPending && <ListSkeleton />}
        {tracks.isError && rows.length === 0 && (
          <ErrorNote message={tracks.error.message} onRetry={() => tracks.refetch()} />
        )}
        {tracks.isSuccess && rows.length === 0 && (
          <p className="py-10 text-title break-words text-muted">
            {search
              ? `Nothing found for "${search}".`
              : 'No songs yet. Upload one to see its beats, key and sections.'}
          </p>
        )}
        {rows.length > 0 && (
          <div className="overflow-hidden rounded-lg border border-card-edge bg-paper shadow-card">
            <TrackRowHeader />
            <ul>
              {rows.map((track) => (
                <TrackRow key={track.id} track={track} />
              ))}
            </ul>
          </div>
        )}
        {rows.length > 0 && tracks.isError && (
          <div className="mt-4">
            <ErrorNote message={tracks.error.message} />
          </div>
        )}
        {tracks.hasNextPage && (
          <div className="mt-6 flex justify-center">
            <Button
              onClick={() => tracks.fetchNextPage()}
              aria-disabled={tracks.isFetchingNextPage}
            >
              {tracks.isFetchingNextPage ? 'Loading' : 'Show more'}
            </Button>
          </div>
        )}
      </div>
    </>
  );
}

/** Reads the address at this moment, because the other filter may have just changed too. */
function setFilter(name: 'q' | 'mine', value: string) {
  window.history.replaceState(null, '', withFilter(window.location.search, name, value));
}

function SearchBox({ search }: { search: string }) {
  const box = useRef<HTMLInputElement>(null);
  const timer = useRef(0); // 0 when nobody is typing
  useEffect(() => () => window.clearTimeout(timer.current), []);

  // The Library link clears the search in the address, so the box has to follow.
  useEffect(() => {
    if (timer.current === 0 && box.current!.value.trim() !== search) box.current!.value = search;
  }, [search]);

  return (
    <div className="relative flex-1">
      <SearchIcon className="pointer-events-none absolute top-3 left-3 size-5 text-muted" />
      <input
        ref={box}
        type="search"
        aria-label="Search by title or artist"
        placeholder="Title or artist"
        maxLength={200}
        defaultValue={search}
        onChange={(event) => {
          const value = event.target.value.trim();
          window.clearTimeout(timer.current);
          timer.current = window.setTimeout(() => {
            timer.current = 0;
            setFilter('q', value);
          }, TYPING_PAUSE_MS);
        }}
        className={`${INPUT} pl-10`}
      />
    </div>
  );
}

function Filter({ mine }: { mine: boolean }) {
  const option = (label: string, value: boolean) => (
    <button
      type="button"
      aria-pressed={mine === value}
      onClick={() => setFilter('mine', value ? '1' : '')}
      className="relative h-9 flex-1 after:absolute after:-inset-1 rounded-sm border border-transparent px-4 font-semibold whitespace-nowrap text-muted hover:text-text aria-pressed:border-control-edge aria-pressed:bg-raised aria-pressed:text-text aria-pressed:shadow-card"
    >
      {label}
    </button>
  );
  return (
    <div
      role="group"
      aria-label="Which songs"
      className="flex h-11 items-center rounded-md border border-card-edge bg-sidebar px-1"
    >
      {option('All songs', false)}
      {option('My uploads', true)}
    </div>
  );
}

function ListSkeleton() {
  return (
    <div role="status" className="rounded-lg border border-card-edge bg-paper">
      <span className="sr-only">Loading songs</span>
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <div key={i} className="flex h-17 items-center border-b border-rule px-5 last:border-0">
          <div className="h-4 w-48 rounded-sm bg-raised" />
        </div>
      ))}
    </div>
  );
}
