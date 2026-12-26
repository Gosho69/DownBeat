import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { PlaylistSong, Track } from '@downbeat/shared';
import {
  crateName,
  firstTicks,
  groupSongs,
  isService,
  otherFileName,
  readReturn,
  songCount,
  tickedTracks,
  toggled,
} from './playlists.ts';

function song(match: PlaylistSong['match'], trackId?: number): PlaylistSong {
  const track = trackId === undefined ? null : ({ id: trackId } as Track);
  return {
    title: 'A song',
    artist: 'Someone',
    duration_s: 200,
    url: '',
    reason: null,
    match,
    track,
  };
}

test('only the two services have pages', () => {
  assert.equal(isService('spotify'), true);
  assert.equal(isService('tidal'), true);
  for (const other of ['', 'Spotify', 'youtube', 'constructor']) {
    assert.equal(isService(other), false);
  }
});

test('the address after the login page of a service', () => {
  assert.equal(readReturn(''), null);
  assert.equal(readReturn('?code=abc'), null); // without a state it is not from us
  assert.deepEqual(readReturn('?code=abc&state=xyz'), { code: 'abc', state: 'xyz' });
  assert.deepEqual(readReturn('?error=access_denied&state=xyz'), {
    problem: 'You cancelled the connection.',
  });
  assert.deepEqual(readReturn('?error=server_error&state=xyz'), {
    problem: 'The connection did not work. Try again.',
  });
});

test('songs are grouped by how sure the match is, and keep their place', () => {
  const songs = [song('none'), song('check', 1), song('strong', 2), song('exact', 3)];
  const groups = groupSongs(songs);
  assert.deepEqual(
    [groups.found, groups.check, groups.missing].map((group) => group.map(({ place }) => place)),
    [[2, 3], [1], [0]],
  );
  assert.deepEqual([...firstTicks(songs)], [2, 3]);
});

test('the name of our file shows only when it is different', () => {
  const file = (title: string, artist: string | null): PlaylistSong => ({
    ...song('exact'),
    track: { title, artist } as Track,
  });
  assert.equal(otherFileName(song('none')), null);
  assert.equal(otherFileName(file('A song', 'Someone')), null);
  assert.equal(otherFileName(file('A song', 'Another')), 'A song, Another');
  assert.equal(otherFileName(file('A song (Live)', 'Someone')), 'A song (Live), Someone');
  assert.equal(otherFileName(file('A song', null)), 'A song');
  assert.equal(otherFileName({ ...file('A song', null), artist: '' }), null);
});

test('ticking and unticking', () => {
  const ticks = new Set([1]);
  assert.deepEqual([...toggled(ticks, 2)], [1, 2]);
  assert.deepEqual([...toggled(ticks, 1)], []);
  assert.deepEqual([...ticks], [1]); // React only notices a new set
});

test('a library song that was found twice counts once', () => {
  const songs = [song('exact', 7), song('strong', 7), song('check', 8), song('none')];
  assert.deepEqual(tickedTracks(songs, firstTicks(songs)), [7]);
  assert.deepEqual(tickedTracks(songs, new Set([1])), [7]); // the other tick is still there
  assert.deepEqual(tickedTracks(songs, new Set([0, 1, 2, 3])), [7, 8]);
  assert.deepEqual(tickedTracks(songs, new Set()), []);
});

test('the crate gets the name of the playlist, at most 60 characters', () => {
  assert.equal(crateName(' Лятна вечер '), 'Лятна вечер');
  assert.equal(crateName('a'.repeat(100)), 'a'.repeat(60));
  assert.equal(crateName(`${'a'.repeat(59)}😀`), 'a'.repeat(59)); // no half emoji
  assert.equal(crateName('  '), 'Playlist');
  assert.equal(crateName(undefined), 'Playlist');
});

test('one song, two songs', () => {
  assert.equal(songCount(1), '1 song');
  assert.equal(songCount(0), '0 songs');
});
