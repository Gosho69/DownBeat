// Every request to FastAPI goes through this file, except the upload itself (see upload.ts).
// The login tokens are httpOnly cookies: the browser sends them and scripts can't read them.

const NO_SERVER = 'The server is not answering. Try again in a moment.';

export class ApiError extends Error {
  status: number; // 0 when there was no answer at all

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** 422: the address has something else than a number, like /studio/abc. */
export function isMissing(error: Error | null): boolean {
  return error instanceof ApiError && [404, 422].includes(error.status);
}

/** FastAPI explains an error in `detail`: a sentence, or a list of the wrong fields. */
export function toApiError(status: number, body: string): ApiError {
  let detail: unknown;
  try {
    detail = JSON.parse(body).detail;
  } catch {
    // Not JSON: the answer came from the Next.js server because FastAPI is down.
  }
  if (typeof detail === 'string') return new ApiError(status, detail);
  if (Array.isArray(detail) && detail.length > 0) {
    return new ApiError(status, `Check the ${detail[0].loc.at(-1)} and try again.`);
  }
  return new ApiError(status, NO_SERVER);
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, NO_SERVER);
  }
}

let refreshing: Promise<boolean> | null = null;

/** Ask for a new access token. Requests that fail at the same moment share one refresh. */
function refreshSession(): Promise<boolean> {
  refreshing ??= send('/auth/refresh', { method: 'POST' })
    .then(async (response) => {
      if (response.ok) return true;
      if (response.status === 401) return false; // the refresh token is gone too: log in again
      throw toApiError(response.status, await response.text());
    })
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

/**
 * Send a request. If the access token has expired, refresh it and send the request once more.
 * The second answer counts, whatever it is, so this can never go round in circles.
 */
export async function api(path: string, init?: RequestInit): Promise<Response> {
  let response = await send(path, init);
  // For /auth/login a 401 means a wrong password.
  if (response.status === 401 && path !== '/auth/login' && (await refreshSession())) {
    response = await send(path, init);
  }
  if (!response.ok) throw toApiError(response.status, await response.text());
  return response;
}

/** Delete the login cookies. */
export async function logout(): Promise<void> {
  // The answer to a running refresh would set new cookies after we have deleted them.
  await refreshing?.catch(() => {});
  await api('/auth/logout', { method: 'POST' });
}

export async function getJson<T>(path: string): Promise<T> {
  return (await api(path)).json();
}

export function postJson(path: string, body: unknown): Promise<Response> {
  return sendJson('POST', path, body);
}

export function sendJson(method: string, path: string, body: unknown): Promise<Response> {
  return api(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}
