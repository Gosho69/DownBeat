import assert from 'node:assert/strict';
import { test } from 'node:test';
import { MutationObserver, onlineManager, QueryObserver } from '@tanstack/react-query';
import { getJson, postJson } from './api.ts';
import { makeClient } from './query-client.ts';

test('without network there is an error, and the page loads when it is back', async (t) => {
  const client = makeClient();
  client.mount(); // as QueryClientProvider does, to hear when the network is back
  t.after(() => {
    onlineManager.setOnline(true);
    client.unmount();
    client.clear();
  });
  globalThis.fetch = async () => {
    if (!onlineManager.isOnline()) throw new TypeError('Failed to fetch');
    return new Response('["a song"]');
  };
  onlineManager.setOnline(false);

  const send = new MutationObserver(client, { mutationFn: () => postJson('/mixes', {}) });
  const songs = new QueryObserver(client, {
    queryKey: ['tracks'],
    queryFn: () => getJson('/tracks'),
    retryDelay: 1,
  });
  t.after(songs.subscribe(() => {}));
  send.mutate().catch(() => {});
  await new Promise((resolve) => setTimeout(resolve, 50));
  assert.match(send.getCurrentResult().error!.message, /not answering/);
  assert.match(songs.getCurrentResult().error!.message, /not answering/);

  onlineManager.setOnline(true);
  await new Promise((resolve) => setTimeout(resolve, 50));
  assert.deepEqual(songs.getCurrentResult().data, ['a song']);
});
