'use client';

import { useState } from 'react';
import type { Genre } from '@downbeat/shared';
import { formatSize, formatTimeLeft, GENRE_NAMES } from '@/lib/format';
import { ACCEPT } from '@/lib/upload';
import { Button } from './button';
import { ChevronDownIcon } from './icons';
import { ErrorNote } from './error-note';
import { INPUT } from './field';
import { useUpload } from './upload-provider';

export function UploadPanel({ onDone }: { onDone: () => void }) {
  const { upload, start } = useUpload();
  const [file, setFile] = useState<File | null>(null);
  const [genre, setGenre] = useState('');
  const [isNew, setIsNew] = useState(false); // chosen after the last try, so its error is old

  if (upload.status === 'sending') return <Progress {...upload} />;

  return (
    <form
      onSubmit={async (event) => {
        event.preventDefault();
        setIsNew(false);
        if (file && (await start(file, (genre || null) as Genre | null))) onDone();
      }}
      className="flex flex-col gap-5 rounded-lg border border-card-edge bg-paper p-5 shadow-card"
    >
      <div className="grid gap-5 md:grid-cols-[1fr_200px_auto] md:items-end">
        <div className="flex min-w-0 flex-col gap-2">
          <label htmlFor="file" className="font-semibold">
            Song file
          </label>
          <span className="relative flex h-11 items-center gap-3 rounded-md border border-input-edge bg-paper-2 pr-3 pl-1 has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-light">
            <span className="shrink-0 rounded-sm border border-control-edge border-b-control-shade bg-raised px-3 py-1.5 font-semibold">
              Choose
            </span>
            <span className={`min-w-0 flex-1 truncate ${file ? '' : 'text-muted'}`}>
              {file ? file.name : 'MP3, WAV, FLAC, up to 50 MB'}
            </span>
            {file && (
              <span className="shrink-0 font-mono text-label text-muted">
                {formatSize(file.size)}
              </span>
            )}
            {/* The real input lies on top, invisible, so clicks, drops and keys all work. */}
            <input
              id="file"
              type="file"
              accept={ACCEPT}
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                setIsNew(true);
              }}
              className="absolute inset-0 cursor-pointer opacity-0"
            />
          </span>
        </div>
        <div className="flex flex-col gap-2">
          <label htmlFor="genre" className="font-semibold">
            Genre <span className="font-normal text-muted">(optional)</span>
          </label>
          <span className="relative">
            <select
              id="genre"
              value={genre}
              onChange={(event) => setGenre(event.target.value)}
              className={`${INPUT} appearance-none pr-10`}
            >
              <option value="">Not sure</option>
              {Object.entries(GENRE_NAMES).map(([value, name]) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </select>
            <ChevronDownIcon className="pointer-events-none absolute top-3 right-3 size-5 text-muted" />
          </span>
        </div>
        <Button type="submit" kind="primary" disabled={!file}>
          Upload
        </Button>
      </div>
      {upload.status === 'failed' && !isNew && <ErrorNote message={upload.message} />}
    </form>
  );
}

type ProgressProps = { name: string; percent: number; secondsLeft: number | null };

function Progress({ name, percent, secondsLeft }: ProgressProps) {
  const { stop } = useUpload();
  const sent = percent === 100;
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-4 rounded-lg border border-card-edge bg-paper p-5 shadow-card">
      <div className="min-w-0 basis-60 grow">
        <div className="flex items-baseline justify-between gap-4">
          <span className="truncate font-semibold">{name}</span>
          <span className="shrink-0 font-mono">
            {sent ? 'Saving' : `${percent}%`}
            {!sent && secondsLeft !== null && (
              <span className="ml-3 text-muted">{formatTimeLeft(secondsLeft)}</span>
            )}
          </span>
        </div>
        <div
          role="progressbar"
          aria-label={`Uploading ${name}`}
          aria-valuenow={percent}
          className="mt-3 h-2 overflow-hidden rounded-sm bg-console"
        >
          <div className="h-full bg-main" style={{ width: `${percent}%` }} />
        </div>
      </div>
      {/* Once everything is sent, the server keeps the song and stopping is too late. */}
      {!sent && <Button onClick={stop}>Stop</Button>}
    </div>
  );
}
