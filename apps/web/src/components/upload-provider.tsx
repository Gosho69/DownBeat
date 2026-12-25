'use client';

import { useQueryClient } from '@tanstack/react-query';
import { createContext, use, useCallback, useEffect, useRef, useState } from 'react';
import type { Genre } from '@downbeat/shared';
import { endSession, isGuestError } from '@/lib/queries';
import { fileProblem, uploadFile } from '@/lib/upload';

type Upload =
  | { status: 'idle' }
  | { status: 'sending'; name: string; percent: number; secondsLeft: number | null }
  | { status: 'failed'; message: string }
  | { status: 'done'; name: string };

type UploadContext = {
  upload: Upload;
  start: (file: File, genre: Genre | null) => Promise<boolean>; // true when it arrived
  stop: () => void;
  clearDone: () => void; // forgets the message of a finished upload
};

const Context = createContext<UploadContext | null>(null);

/** Holds the upload outside the library page, so it goes on while you open a song. */
export function UploadProvider({ children }: { children: React.ReactNode }) {
  const client = useQueryClient();
  const [upload, setUpload] = useState<Upload>({ status: 'idle' });
  const running = useRef<AbortController | null>(null);

  // Logging out closes this provider. The rest of the song must not be sent any more.
  useEffect(() => () => running.current?.abort(), []);

  // Closing or reloading the tab would lose the song, so the browser asks first.
  const sending = upload.status === 'sending';
  useEffect(() => {
    if (!sending) return;
    const ask = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', ask);
    return () => window.removeEventListener('beforeunload', ask);
  }, [sending]);

  async function start(file: File, genre: Genre | null): Promise<boolean> {
    if (running.current) return false; // a second click must not send the song twice
    const problem = fileProblem(file);
    if (problem) {
      setUpload({ status: 'failed', message: problem });
      return false;
    }

    const controller = new AbortController();
    running.current = controller;
    const { name, size } = file;
    const startedAt = Date.now();
    setUpload({ status: 'sending', name, percent: 0, secondsLeft: null });
    const onProgress = (sent: number) => {
      const seconds = (Date.now() - startedAt) / 1000;
      setUpload({
        status: 'sending',
        name,
        percent: Math.min(100, Math.floor((100 * sent) / size)),
        // The speed of the first second says little.
        secondsLeft: seconds > 1 ? (seconds * (size - sent)) / sent : null,
      });
    };

    try {
      await uploadFile(file, genre, onProgress, controller.signal);
      setUpload({ status: 'done', name });
      return true;
    } catch (error) {
      if (isGuestError(error)) endSession(client);
      setUpload(
        controller.signal.aborted
          ? { status: 'idle' }
          : { status: 'failed', message: (error as Error).message },
      );
      return false;
    } finally {
      running.current = null;
      // Also after a lost connection, because the song may have arrived.
      client.invalidateQueries({ queryKey: ['tracks'] });
    }
  }

  function stop() {
    if (running.current) running.current.abort();
    else setUpload({ status: 'idle' });
  }

  const clearDone = useCallback(
    () => setUpload((last) => (last.status === 'done' ? { status: 'idle' } : last)),
    [],
  );

  return <Context value={{ upload, start, stop, clearDone }}>{children}</Context>;
}

export function useUpload(): UploadContext {
  const context = use(Context);
  if (!context) throw new Error('useUpload needs an UploadProvider around it');
  return context;
}
