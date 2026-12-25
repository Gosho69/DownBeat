'use client';

import { useSearchParams } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { withFilter } from '@/lib/format';
import { Button } from './button';
import { SearchBox } from './search-box';
import { TrackList } from './track-list';
import { UploadPanel } from './upload-panel';
import { useUpload } from './upload-provider';

export function Library() {
  // The search lives in the URL, so it is still there after opening a song and going back.
  const params = useSearchParams();
  const search = params.get('q') ?? '';
  const mine = params.get('mine') === '1';

  const { upload, stop, clearDone } = useUpload();
  useEffect(() => clearDone, [clearDone]); // leaving the page: the message has been read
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
        <SearchBox search={search} onSearch={(value) => setFilter('q', value)} />
        <Filter mine={mine} />
      </div>

      <div className="mt-4">
        <TrackList search={search} mine={mine} />
      </div>
    </>
  );
}

/** Reads the address at this moment, because the other filter may have just changed too. */
function setFilter(name: 'q' | 'mine', value: string) {
  window.history.replaceState(null, '', withFilter(window.location.search, name, value));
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
