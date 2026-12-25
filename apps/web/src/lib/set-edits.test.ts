import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import { onlineManager, QueryClient } from '@tanstack/react-query';
import type { DjSet } from '@downbeat/shared';
import { createSetEdits, setKey, setsKey } from './set-edits.ts';

const tick = () => new Promise((resolve) => setTimeout(resolve));

// The name stands for the whole set: every edit adds a letter.
const djSet = (name: string) => ({ id: 1, name }) as DjSet;

let client: QueryClient;
let errors: (Error | null)[];
let requests: { name: string; answer: (name: string) => void; fail: () => void }[];
let edit: ReturnType<typeof createSetEdits>;

beforeEach(() => {
  client = new QueryClient();
  client.setQueryData(setKey(1), djSet('a'));
  errors = [];
  requests = [];
  edit = createSetEdits(client, 1, (error) => errors.push(error));
});

const shown = () => client.getQueryData<DjSet>(setKey(1))!.name;

function add(letter: string) {
  edit(
    (set) => ({ ...set, name: set.name + letter }),
    (next) =>
      new Promise((resolve, reject) => {
        requests.push({
          name: next.name,
          answer: (name) => resolve(djSet(name)),
          fail: () => reject(new Error('no server')),
        });
      }),
  );
}

test('quick edits are shown at once and sent one after another', async () => {
  add('b');
  add('c');
  add('d');
  assert.equal(shown(), 'abcd'); // in the same moment, before any answer
  await tick();
  assert.deepEqual(
    requests.map(({ name }) => name),
    ['ab'],
  );
  requests[0].answer('ab');
  await tick();
  assert.equal(shown(), 'abcd'); // the first answer doesn't know c and d
  requests[1].answer('abc');
  await tick();
  assert.equal(shown(), 'abcd');
  requests[2].answer('abcd, saved');
  await tick();
  assert.equal(shown(), 'abcd, saved');
  assert.deepEqual(
    requests.map(({ name }) => name),
    ['ab', 'abc', 'abcd'],
  );
});

test('an older answer to loading the set does not undo an edit', async () => {
  let answerLoad: (set: DjSet) => void = () => {};
  const load = client
    .fetchQuery({
      queryKey: setKey(1),
      queryFn: () => new Promise<DjSet>((resolve) => (answerLoad = resolve)),
    })
    .catch(() => {});
  add('b');
  answerLoad(djSet('a'));
  await tick();
  assert.equal(shown(), 'ab');
  requests[0].answer('ab');
  await load;
  await tick();
  assert.equal(shown(), 'ab');
});

test('after an error the page shows what the server has, and later edits work', async () => {
  add('b');
  add('c');
  add('d');
  await tick();
  requests[0].answer('ab');
  await tick();
  requests[1].fail();
  await tick();
  assert.equal(requests.length, 2); // d was made on top of c, so it is not sent
  assert.equal(shown(), 'ab');
  assert.equal(errors.at(-1)?.message, 'no server');
  assert.equal(client.getQueryState(setKey(1))?.isInvalidated, true);

  add('e');
  assert.equal(errors.at(-1), null);
  await tick();
  assert.equal(requests[2].name, 'abe');
  requests[2].answer('abe');
  await tick();
  assert.equal(shown(), 'abe');
});

test('the list of sets is loaded again after the last answer', async () => {
  client.setQueryData(setsKey, []);
  const isOld = () => client.getQueryState(setsKey)?.isInvalidated;
  add('b');
  add('c');
  await tick();
  requests[0].answer('ab');
  await tick();
  assert.equal(isOld(), false);
  requests[1].answer('abc');
  await tick();
  assert.equal(isOld(), true);
});

test('an edit without a network fails at once, and does not look saved', async () => {
  onlineManager.setOnline(false);
  try {
    add('b');
    await tick();
    requests[0].fail();
    await tick();
    assert.equal(shown(), 'a');
    assert.equal(errors.at(-1)?.message, 'no server');
  } finally {
    onlineManager.setOnline(true);
  }
});
