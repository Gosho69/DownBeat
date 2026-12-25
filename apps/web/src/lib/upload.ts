import type { Genre, Track } from '@downbeat/shared';
import { api, ApiError, toApiError } from './api';

// The same limits as the API. Checking here saves sending 50 MB only to have it refused.
const EXTENSIONS = ['.mp3', '.wav', '.flac', '.aiff', '.aif', '.m4a', '.aac', '.ogg'];
const MAX_MB = 50;

export const ACCEPT = EXTENSIONS.join(',');

/** What is wrong with the file, or null. */
export function fileProblem(file: File): string | null {
  if (!EXTENSIONS.some((extension) => file.name.toLowerCase().endsWith(extension))) {
    return 'This is not a sound file we can read. Use MP3, WAV, FLAC, AIFF, M4A, AAC or OGG.';
  }
  if (file.size > MAX_MB * 2 ** 20) return `The file is larger than ${MAX_MB} MB.`;
  return file.size === 0 ? 'The file is empty.' : null;
}

/** Send the file. XMLHttpRequest, because fetch can't tell how much has been sent. */
export async function uploadFile(
  file: File,
  genre: Genre | null,
  onProgress: (sentBytes: number) => void,
  signal: AbortSignal,
): Promise<Track> {
  // Renews the login first if it has expired, or the whole file would be sent for nothing.
  await api('/auth/me');
  signal.throwIfAborted();

  const query = new URLSearchParams({ filename: file.name });
  if (genre) query.set('genre', genre);
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('POST', `/api/tracks?${query}`);
    request.upload.onprogress = (event) => onProgress(event.loaded);
    request.onload = () => {
      if (request.status === 202) resolve(JSON.parse(request.responseText));
      else reject(toApiError(request.status, request.responseText));
    };
    request.onerror = () => reject(new ApiError(0, 'The connection was lost. Try again.'));
    request.onabort = () => reject(signal.reason);
    signal.addEventListener('abort', () => request.abort());
    request.send(file);
  });
}
