import type * as Api from './api';
import type * as SessionStore from './session';

// The keychain of the phone.
let mockKeychain: Record<string, string>;
let mockKeychainBroken: boolean; // reading and deleting still work
jest.mock('expo-secure-store', () => ({
  getItem: (key: string) => mockKeychain[key] ?? null,
  setItem: (key: string, value: string) => {
    if (mockKeychainBroken) throw new Error('User interaction is not allowed');
    mockKeychain[key] = value;
  },
  deleteItemAsync: async (key: string) => {
    delete mockKeychain[key];
  },
}));

const USER = { id: 1, email: 'ana@mail.com', role: 'user' };
const OTHER_USER = { id: 2, email: 'ben@mail.com', role: 'user' };
const EXPIRED = { accessToken: 'old', refreshToken: 'refresh-1', user: USER };

type Request = { path: string; token?: string };
type Reply = { status: number; body?: unknown };

let requests: Request[];
let serve: (request: Request) => Reply | Promise<Reply>;
let store: typeof SessionStore;
let client: typeof Api;

/** Start the app again. What it keeps in memory is gone, the keychain stays. */
function restart() {
  jest.resetModules();
  store = jest.requireActual('./session');
  client = jest.requireActual('./api');
}

const savedSession = () => JSON.parse(mockKeychain.session ?? 'null');
const paths = () => requests.map((request) => request.path);
const refused = { status: 401, body: { detail: 'Please log in' } };
const newTokens = { status: 200, body: { access_token: 'new', refresh_token: 'refresh-2' } };

/** Hold back an answer until the test wants it. */
function hold(reply: Reply) {
  let release = () => {};
  const answer = new Promise<Reply>((resolve) => (release = () => resolve(reply)));
  return { answer, release };
}

const tick = () => new Promise<void>((resolve) => setImmediate(resolve));

/** A logged-in user with an expired access token, and a server that gives a new one. */
beforeEach(() => {
  mockKeychain = { session: JSON.stringify(EXPIRED) };
  mockKeychainBroken = false;
  requests = [];
  serve = ({ path, token }) => {
    if (path === '/auth/refresh') return newTokens;
    return token === 'new' ? { status: 200, body: [] } : refused;
  };
  globalThis.fetch = jest.fn(async (url: string, init: RequestInit) => {
    const headers = init.headers as Record<string, string>;
    const request = {
      path: url.replace(/^http:\/\/[^/]+/, ''),
      token: headers.Authorization?.replace('Bearer ', ''),
    };
    requests.push(request);
    const { status, body = {} } = await serve(request);
    return new Response(typeof body === 'string' ? body : JSON.stringify(body), { status });
  }) as unknown as typeof fetch;
  restart();
});

afterEach(() => jest.useRealTimers());

test('an expired token is refreshed, saved, and the request is sent again', async () => {
  await client.api('/crates');
  expect(requests).toEqual([
    { path: '/crates', token: 'old' },
    { path: '/auth/refresh', token: undefined },
    { path: '/crates', token: 'new' },
  ]);
  expect(savedSession()).toEqual({ accessToken: 'new', refreshToken: 'refresh-2', user: USER });
});

test('requests that fail together share one refresh', async () => {
  await Promise.all([client.api('/crates'), client.api('/inbox'), client.api('/discover')]);
  expect(paths().filter((path) => path === '/auth/refresh')).toHaveLength(1);
  expect(paths()).toHaveLength(7);
});

test('a slow request that fails after the refresh uses the new token', async () => {
  const slow = hold(refused);
  const usual = serve;
  serve = (request) =>
    request.path === '/slow' && request.token === 'old' ? slow.answer : usual(request);
  const request = client.api('/slow');
  await client.api('/crates');
  slow.release();
  await request;
  expect(paths().filter((path) => path === '/auth/refresh')).toHaveLength(1);
});

test('a refused refresh logs the user out', async () => {
  serve = () => refused;
  await expect(client.api('/crates')).rejects.toMatchObject({
    status: 401,
    message: 'Please log in',
  });
  expect(paths()).toEqual(['/crates', '/auth/refresh']);
  expect(store.getSession()).toBeNull();
  expect(savedSession()).toBeNull();
});

test.each([
  ['no network', () => Promise.reject(new TypeError('Network request failed')), 0],
  ['a broken server', () => ({ status: 503, body: 'Service Unavailable' }), 503],
  ['the login page of a hotel Wi-Fi', () => ({ status: 200, body: '<html>' }), 0],
  ['a 401 of something else', () => ({ status: 401, body: '<html>' }), 0],
])('%s during the refresh keeps the user logged in', async (_, refresh, status) => {
  serve = ({ path }) => (path === '/auth/refresh' ? refresh() : refused);
  await expect(client.api('/crates')).rejects.toMatchObject({ status });
  expect(store.getSession()).toEqual(EXPIRED);
  expect(savedSession()).toEqual(EXPIRED);
});

test('a request that is refused again after the refresh is not sent a third time', async () => {
  serve = ({ path }) => (path === '/auth/refresh' ? newTokens : refused);
  await expect(client.api('/crates')).rejects.toMatchObject({ status: 401 });
  expect(requests).toHaveLength(3);
});

test('logging out during a refresh stays logged out', async () => {
  const refresh = hold(newTokens);
  serve = ({ path }) => (path === '/auth/refresh' ? refresh.answer : refused);
  const request = client.api('/crates');
  await tick();
  client.logout();
  refresh.release();
  await expect(request).rejects.toMatchObject({ status: 401 });
  expect(store.getSession()).toBeNull();
  expect(savedSession()).toBeNull();
  expect(paths()).toEqual(['/crates', '/auth/refresh']);
});

test('a request of the last user is never sent again as the next one', async () => {
  const slow = hold(refused);
  serve = () => slow.answer;
  const request = client.api('/swipes/1', { method: 'PUT', body: { liked: true } });
  await tick();
  const other = { accessToken: 'new', refreshToken: 'refresh-3', user: OTHER_USER };
  store.setSession(other);
  slow.release();
  await expect(request).rejects.toMatchObject({ status: 401 });
  expect(requests).toHaveLength(1);
  expect(store.getSession()).toEqual(other);
});

test('a dead network ends after ten seconds', async () => {
  jest.useFakeTimers();
  globalThis.fetch = jest.fn(
    (_, init) =>
      new Promise((_, reject) => init.signal.addEventListener('abort', () => reject(new Error()))),
  ) as unknown as typeof fetch;
  const result = expect(client.api('/crates')).rejects.toMatchObject({ status: 0 });
  await jest.advanceTimersByTimeAsync(10_000);
  await result;
  expect(store.getSession()).toEqual(EXPIRED);
});

test('a keychain that refuses to save does not stop a refresh', async () => {
  mockKeychainBroken = true;
  await client.api('/crates');
  expect(store.getSession()).toMatchObject({ accessToken: 'new' });
  expect(savedSession()).toEqual(EXPIRED); // its refresh token is still good for the next start
});

test('logging out works when the keychain refuses to save, also after a restart', async () => {
  mockKeychainBroken = true;
  client.logout();
  expect(store.getSession()).toBeNull();
  await tick();
  restart();
  expect(store.getSession()).toBeNull();
});

test.each([
  ['403 page', { status: 403, body: '<html>' }],
  ['404 as other JSON', { status: 404, body: { error: 'not found' } }],
  ['200 page', { status: 200, body: '<html>' }],
])('a %s of something else counts as no answer', async (_, reply) => {
  serve = () => reply;
  const change = client.api('/swipes/1', { method: 'PUT', body: { liked: true } });
  await expect(change).rejects.toMatchObject({ status: 0 });
});

test('a real refusal and an empty answer of the API are kept as they are', async () => {
  serve = () => ({ status: 404, body: { detail: 'Track not found' } });
  await expect(client.api('/swipes/1')).rejects.toMatchObject({ status: 404 });
  globalThis.fetch = jest.fn(async () => new Response(null, { status: 204 }));
  expect(await client.api('/swipes/1')).toBe('');
});

test('login saves the tokens and the user, also for the next start without network', async () => {
  mockKeychain = {};
  restart();
  serve = ({ path }) => (path === '/auth/login' ? newTokens : { status: 200, body: USER });
  await client.login('ana@mail.com', 'secret12');
  expect(requests[1]).toEqual({ path: '/auth/me', token: 'new' });
  restart();
  expect(store.getSession()).toMatchObject({ accessToken: 'new', user: USER });
});

test('a wrong password gives the sentence of the API and no refresh', async () => {
  store.setSession(null);
  serve = () => ({ status: 401, body: { detail: 'Wrong email or password' } });
  await expect(client.login('ana@mail.com', 'x')).rejects.toMatchObject({
    status: 401,
    message: 'Wrong email or password',
  });
  expect(paths()).toEqual(['/auth/login']);
});

test('the errors of FastAPI become sentences', () => {
  const wrongEmail = '{"detail": [{"loc": ["body", "email"], "msg": "value is not valid"}]}';
  expect(client.toApiError(422, wrongEmail).message).toBe('Check the email and try again.');
  expect(client.toApiError(500, 'Internal Server Error').message).toMatch(/not answering/);
});
