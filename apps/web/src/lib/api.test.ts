import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import { api, ApiError, logout, toApiError } from './api.ts';

let requests: string[];
let sessionValid: boolean;
let refreshStatus: number;

/** A server whose access token has expired. A successful refresh makes it valid again. */
beforeEach(() => {
  requests = [];
  sessionValid = false;
  refreshStatus = 200;
  globalThis.fetch = async (url) => {
    requests.push(String(url));
    if (url === '/api/auth/refresh') {
      sessionValid = refreshStatus === 200;
      return new Response('{}', { status: refreshStatus });
    }
    return new Response('{"detail": "Please log in"}', { status: sessionValid ? 200 : 401 });
  };
});

test('an expired token is refreshed and the request is sent again', async () => {
  assert.equal((await api('/tracks')).status, 200);
  assert.deepEqual(requests, ['/api/tracks', '/api/auth/refresh', '/api/tracks']);
});

test('requests that fail together share one refresh', async () => {
  await Promise.all([api('/tracks'), api('/auth/me'), api('/tracks/1')]);
  assert.equal(requests.filter((url) => url === '/api/auth/refresh').length, 1);
});

test('a refused refresh ends after one try', async () => {
  refreshStatus = 401;
  await assert.rejects(api('/tracks'), { status: 401 });
  assert.deepEqual(requests, ['/api/tracks', '/api/auth/refresh']);
});

test('a request that is still refused after the refresh is not sent a third time', async () => {
  globalThis.fetch = async (url) => {
    requests.push(String(url));
    return new Response('{}', { status: url === '/api/auth/refresh' ? 200 : 401 });
  };
  await assert.rejects(api('/tracks'), { status: 401 });
  assert.equal(requests.length, 3);
});

test('a broken server during the refresh does not look like a logout', async () => {
  refreshStatus = 503;
  await assert.rejects(api('/tracks'), { status: 503 });
});

test('logout waits for a running refresh, whose answer would log the user in again', async () => {
  let answerRefresh = () => {};
  globalThis.fetch = async (url) => {
    requests.push(String(url));
    if (url === '/api/auth/refresh') {
      await new Promise<void>((resolve) => (answerRefresh = resolve));
      requests.push('refreshed');
    }
    return new Response('{}', { status: requests.length === 1 ? 401 : 200 });
  };
  const request = api('/tracks');
  await new Promise((resolve) => setTimeout(resolve));
  const loggingOut = logout();
  await new Promise((resolve) => setTimeout(resolve));
  answerRefresh();
  await Promise.all([request, loggingOut]);
  assert.ok(requests.indexOf('refreshed') < requests.indexOf('/api/auth/logout'));
});

test('a wrong password does not start a refresh', async () => {
  await assert.rejects(api('/auth/login', { method: 'POST' }), { message: 'Please log in' });
  assert.deepEqual(requests, ['/api/auth/login']);
});

test('no connection gives a plain message', async () => {
  globalThis.fetch = async () => {
    throw new TypeError('Failed to fetch');
  };
  await assert.rejects(api('/tracks'), (error: ApiError) => {
    assert.equal(error.status, 0);
    assert.match(error.message, /not answering/);
    return true;
  });
});

test('the errors of FastAPI become sentences', () => {
  assert.equal(toApiError(409, '{"detail": "Taken"}').message, 'Taken');
  const wrongEmail = '{"detail": [{"loc": ["body", "email"], "msg": "value is not valid"}]}';
  assert.equal(toApiError(422, wrongEmail).message, 'Check the email and try again.');
  assert.match(toApiError(500, 'Internal Server Error').message, /not answering/);
});
