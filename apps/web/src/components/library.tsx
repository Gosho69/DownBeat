'use client';

import { useInfiniteQuery } from '@tanstack/react-query';
import { useSearchParams } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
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
  const rows = tracks.data?.pages.flat() ?? [];

  const { upload, stop } = useUpload();
  const [open, setOpen] = useState(false);
  // Also open when you come back to this page while a song is uploading or after it failed.
  const panelOpen = open || upload.status === 'sending' || upload.status === 'failed';

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="font-display text-display-xl font-black tracking-[-0.02em]">Library</h1>
        <Button
          kind={panelOpen ? 'secondary' : 'primary'}
          aria-expanded={panelOpen}
          disabled={upload.status === 'sending'}
          onClick={() => {
            stop(); // clears the message of the last upload
            setOpen(!panelOpen);
          }}
        >
          {panelOpen ? 'Close' : 'Upload a song'}
        </Button>
      </div>

      {panelOpen && (
        <div className="mt-6">
          <UploadPanel onDone={() => setOpen(false)} />
        </div>
      )}
      <p role="status" className={upload.status === 'done' ? 'mt-4 text-success' : 'sr-only'}>
        {upload.status === 'done' && `${upload.name} is uploaded.`}
      </p>

      <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:items-center">
        <SearchBox search={search} mine={mine} />
        <Filter search={search} mine={mine} />
      </div>

      <div className="mt-4">
        {tracks.isPending && <ListSkeleton />}
        {tracks.isError && rows.length === 0 && (
          <ErrorNote message={tracks.error.message} onRetry={() => tracks.refetch()} />
        )}
        {tracks.isSuccess && rows.length === 0 && (
          <p className="py-10 text-title text-muted">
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

function setFilters(search: string, mine: boolean) {
  const params = new URLSearchParams();
  if (search) params.set('q', search);
  if (mine) params.set('mine', '1');
  window.history.replaceState(null, '', `/library?${params}`);
}

function SearchBox({ search, mine }: { search: string; mine: boolean }) {
  const [text, setText] = useState(search);
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  return (
    <div className="relative flex-1">
      <SearchIcon className="pointer-events-none absolute top-3 left-3 size-5 text-muted" />
      <input
        type="search"
        aria-label="Search by title or artist"
        placeholder="Title or artist"
        maxLength={200}
        value={text}
        onChange={(event) => {
          const value = event.target.value;
          setText(value);
          window.clearTimeout(timer.current);
          timer.current = window.setTimeout(() => setFilters(value.trim(), mine), TYPING_PAUSE_MS);
        }}
        className={`${INPUT} pl-10`}
      />
    </div>
  );
}

function Filter({ search, mine }: { search: string; mine: boolean }) {
  const option = (label: string, value: boolean) => (
    <button
      type="button"
      aria-pressed={mine === value}
      onClick={() => setFilters(search, value)}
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
