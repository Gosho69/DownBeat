import assert from 'node:assert/strict';
import { test } from 'node:test';
import { asSentence, formatTime, formatTimeLeft, licenceName, safeNext } from './format.ts';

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

test('the login page only sends people to our own pages', () => {
  assert.equal(safeNext('/tracks/12'), '/tracks/12');
  for (const bad of [null, '', 'https://evil.com', '//evil.com', '/\\evil.com', '/login']) {
    assert.equal(safeNext(bad), '/library');
  }
});
