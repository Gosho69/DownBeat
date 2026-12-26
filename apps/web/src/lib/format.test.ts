import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  asSentence,
  deckId,
  formatTime,
  formatTimeLeft,
  licenceName,
  safeNext,
  studioUrl,
  withFilter,
} from './format.ts';

test('times', () => {
  assert.equal(formatTime(0), '0:00');
  assert.equal(formatTime(59.99), '0:59');
  assert.equal(formatTime(754), '12:34');
  assert.equal(formatTimeLeft(0.2), '1 s left');
  assert.equal(formatTimeLeft(61), '2 min left');
});

test('error texts become sentences', () => {
  assert.equal(asSentence('no beats found'), 'No beats found.');
  assert.equal(asSentence('The analysis failed.'), 'The analysis failed.');
});

test('licence names', () => {
  assert.equal(
    licenceName('http://creativecommons.org/licenses/by-nc-sa/2.0/de/'),
    'CC BY-NC-SA 2.0',
  );
  assert.equal(licenceName('https://example.com'), 'Licence');
});

test('changing one filter of the library keeps the other', () => {
  assert.equal(withFilter('', 'q', 'a&b'), '/library?q=a%26b');
  assert.equal(withFilter('?q=house', 'mine', '1'), '/library?q=house&mine=1');
  assert.equal(withFilter('?q=house&mine=1', 'q', ''), '/library?mine=1');
  assert.equal(withFilter('?q=house', 'q', ''), '/library');
});

test('the filters also work without URLSearchParams.size, as in Safari 16', (t) => {
  t.mock.getter(URLSearchParams.prototype, 'size', () => undefined);
  assert.equal(withFilter('', 'q', 'house'), '/library?q=house');
});

test('the songs of the studio are in its address', () => {
  assert.equal(studioUrl(12, 34), '/studio?a=12&b=34');
  assert.equal(studioUrl(null, 34), '/studio?b=34');
  assert.equal(studioUrl(null, null), '/studio');
  assert.equal(deckId('12'), 12);
  for (const bad of [null, '', '0', '-1', '1.5', 'abc']) assert.equal(deckId(bad), null);
});

test('the login page only sends people to our own pages', () => {
  assert.equal(safeNext('/tracks/12'), '/tracks/12');
  assert.equal(safeNext('/library?q=house&mine=1'), '/library?q=house&mine=1');
  assert.equal(safeNext('/studio?a=12&b=34'), '/studio?a=12&b=34');
  assert.equal(safeNext('/studio/5'), '/studio/5');
  assert.equal(safeNext('/sets'), '/sets');
  assert.equal(safeNext('/sets/7'), '/sets/7');
  // Someone whose login ended while they were at Spotify. The code has to survive the login page.
  assert.equal(safeNext('/connections?code=a&state=b'), '/connections?code=a&state=b');
  for (const bad of [
    null,
    '',
    'https://evil.com',
    '//evil.com',
    '/\\evil.com',
    '/login',
    '/settings',
  ]) {
    assert.equal(safeNext(bad), '/library');
  }
});
