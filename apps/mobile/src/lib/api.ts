// Every request to FastAPI goes through this file.
// The web app has its tokens in cookies. The phone sends them itself, see session.ts.
import type { User } from '@downbeat/shared';
import { API_URL } from './config';
import { getSession, setSession, type Session } from './session';

const NO_SERVER = 'The server is not answering. Try again in a moment.';
const TIMEOUT_MS = 10_000;

export class ApiError extends Error {
  status: number; // 0 when there was no answer at all

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** FastAPI explains an error in `detail`: a sentence, or a list of the wrong fields. */
export function toApiError(status: number, body: string): ApiError {
  let detail: unknown;
  try {
    detail = JSON.parse(body).detail;
  } catch {
    // Not JSON: the server crashed.
  }
  if (typeof detail === 'string') return new ApiError(status, detail);
  if (Array.isArray(detail) && detail.length > 0) {
    return new ApiError(status, `Check the ${detail[0].loc.at(-1)} and try again.`);
  }
  return new ApiError(status, NO_SERVER);
}

type Options = { method?: string; body?: object };
type Answer = { status: number; body: string };

/**
 * Whether FastAPI wrote this answer. The login page of a hotel Wi-Fi answers every request too. Its
 * 401 must not log anyone out, and its 200 or 403 says nothing about a change we wanted to save.
 */
function isFromApi({ status, body }: Answer): boolean {
  if (status === 204 || status >= 500) return true;
  try {
    const json = JSON.parse(body);
    return status < 400 || json.detail !== undefined;
  } catch {
    return false;
  }
}

async function send(path: string, options: Options = {}, accessToken?: string): Promise<Answer> {
  const headers: Record<string, string> = {};
  if (options.body) headers['Content-Type'] = 'application/json';
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;

  // Without a time limit, a request can hang for minutes when the Wi-Fi is on but dead.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const response = await fetch(`${API_URL}${path}`, {
      method: options.method,
      headers,
      body: options.body && JSON.stringify(options.body),
      signal: controller.signal,
    });
    const answer = { status: response.status, body: await response.text() };
    if (!isFromApi(answer)) throw new Error('Something else answered');
    return answer;
  } catch {
    throw new ApiError(0, NO_SERVER);
  } finally {
    clearTimeout(timer);
  }
}

/** The body of a good answer. */
function bodyOf(answer: Answer): string {
  if (answer.status < 200 || answer.status > 299) throw toApiError(answer.status, answer.body);
  return answer.body;
}

let refreshing: Promise<Session | null> | null = null;

/** A session with a new access token in place of an expired one, or null if it is over. */
async function renew(expired: Session): Promise<Session | null> {
  const current = getSession();
  // Logged out, or someone else logged in. Their tokens must not be used for this request.
  if (current?.user.id !== expired.user.id) return null;
  if (current !== expired) return current; // another request has renewed it already
  // Requests that fail at the same moment share one refresh.
  refreshing ??= refresh(expired).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function refresh(expired: Session): Promise<Session | null> {
  // No network throws here, so the user stays logged in.
  const answer = await send('/auth/refresh', {
    method: 'POST',
    body: { refresh_token: expired.refreshToken },
  });
  if (getSession() !== expired) return null; // logged out while we waited: save nothing
  if (answer.status === 401) {
    setSession(null, true); // the refresh token is not valid any more either: log in again
    return null;
  }
  const session = { ...readTokens(answer), user: expired.user };
  setSession(session);
  return session;
}

function readTokens(answer: Answer) {
  const tokens = JSON.parse(bodyOf(answer));
  return { accessToken: tokens.access_token, refreshToken: tokens.refresh_token };
}

/**
 * Send a request as the logged-in user and return the body of the answer. If the access token has
 * expired, refresh it and send the request once more. The second answer counts, whatever it is, so
 * this can never go round in circles.
 */
export async function api(path: string, options?: Options): Promise<string> {
  const session = getSession();
  let answer = await send(path, options, session?.accessToken);
  if (answer.status === 401 && session) {
    const renewed = await renew(session);
    if (renewed) answer = await send(path, options, renewed.accessToken);
  }
  return bodyOf(answer);
}

export async function getJson<T>(path: string): Promise<T> {
  return JSON.parse(await api(path));
}

export async function register(email: string, password: string): Promise<void> {
  await api('/auth/register', { method: 'POST', body: { email, password } });
}

export async function login(email: string, password: string): Promise<void> {
  const body = { email, password, client: 'mobile' };
  const tokens = readTokens(await send('/auth/login', { method: 'POST', body }));
  const user: User = JSON.parse(bodyOf(await send('/auth/me', {}, tokens.accessToken)));
  setSession({ ...tokens, user });
}

/** The server keeps no list of logins, so forgetting the tokens is all there is to do. */
export function logout() {
  setSession(null);
}

export async function serverAnswers(): Promise<boolean> {
  try {
    return (await send('/health')).status === 200;
  } catch {
    return false;
  }
}
