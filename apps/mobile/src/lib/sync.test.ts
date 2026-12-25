import type { Track } from '@downbeat/shared';
import { requestFor, topOf, type Action, type Crate } from './actions';
import type * as Crates from './crates';
import type * as SessionStore from './session';
import type * as Sync from './sync';
import { openTestDatabase } from './test-database';

// These two survive a restart of the app.
let mockDatabase: ReturnType<typeof openTestDatabase>;
let mockKeychain: Record<string, string>;
jest.mock('expo-sqlite', () => ({ openDatabaseSync: () => mockDatabase }));
jest.mock('expo-secure-store', () => ({
  getItem: (key: string) => mockKeychain[key] ?? null,
  setItem: (key: string, value: string) => {
    mockKeychain[key] = value;
  },
}));
jest.mock('expo-network', () => ({ addNetworkStateListener: jest.fn() }));

const SONGS = Array.from({ length: 60 }, (_, id) => ({ id, title: `Song ${id}` }) as Track);
const DECK = 6; // songs per GET /discover

type Reply = { status: number; body?: unknown };

/** FastAPI in short: the rules of discover.py and crates.py. */
function newServer() {
  const swipes = new Map<number, boolean>(); // the oldest decision first
  const crates = new Map<string, { name: string; tracks: number[] }>();
  const isFiled = (id: number) => [...crates.values()].some(({ tracks }) => tracks.includes(id));

  function handle(method: string, path: string, body?: { liked: boolean; name: string }): Reply {
    const [, table, id, , trackId] = path.split(/[/?]/);
    const swipe = Number(id);
    const track = Number(trackId);
    const crate = crates.get(id);
    if (method === 'GET') return { status: 200, body: read(table) };
    if (table === 'swipes') {
      if (method === 'DELETE' || swipes.get(swipe) !== body!.liked) swipes.delete(swipe);
      if (method === 'PUT') swipes.set(swipe, body!.liked);
    } else if (trackId === undefined) {
      if (method === 'DELETE') crates.delete(id);
      else crates.set(id, { tracks: [], ...crate, name: body!.name });
    } else if (method === 'DELETE') {
      if (crate) crate.tracks = crate.tracks.filter((other) => other !== track);
    } else if (!crate) {
      return { status: 404, body: { detail: 'Crate not found' } };
    } else if (!crate.tracks.includes(track)) {
      crate.tracks.push(track);
    }
    return { status: 204 };
  }

  function read(table: string) {
    if (table === 'inbox')
      return [...swipes].filter(([id, liked]) => liked && !isFiled(id)).map(([id]) => SONGS[id]);
    if (table === 'discover')
      return SONGS.filter(({ id }) => !swipes.has(id) && !isFiled(id)).slice(0, DECK);
    return [...crates].map(([id, { name, tracks }]) => ({
      id,
      name,
      tracks: tracks.map((track) => SONGS[track]),
    }));
  }
  return { handle, read };
}

const USER = { id: 1, email: 'ana@mail.com', role: 'user' };
const OTHER_USER = { id: 2, email: 'ben@mail.com', role: 'user' };
const login = (user: typeof USER) => ({ accessToken: 'a', refreshToken: 'r', user });

let server: ReturnType<typeof newServer>;
let sent: string[]; // every change that arrived at the server
let network: (deliver: () => Reply) => Reply | Promise<Reply>;
let starts = 0;
let phone: typeof Sync;
let session: typeof SessionStore;

const toText = (body: unknown = '') => (typeof body === 'string' ? body : JSON.stringify(body));

/** Start the app again, as after a crash. An answer that is still on its way finds nobody. */
function restart() {
  const thisStart = ++starts;
  jest.resetModules();
  session = jest.requireActual('./session');
  phone = jest.requireActual('./sync');
  globalThis.fetch = jest.fn(async (url: string, { method = 'GET', body }: RequestInit) => {
    const path = url.replace(/^http:\/\/[^/]+/, '');
    try {
      const { status, body: answer } = await network(() => {
        if (thisStart !== starts) throw new Error('Never left the phone');
        if (method !== 'GET') sent.push(`${method} ${path}`);
        return server.handle(method, path, body && JSON.parse(body as string));
      });
      // Not a real Response: reading that takes a moment in which the app could not "die".
      return { status, text: async () => toText(answer) };
    } finally {
      if (thisStart !== starts) await new Promise(() => {}); // the app that asked is dead
    }
  }) as unknown as typeof fetch;
}

const view = () => phone.getLibrary();
const ids = (tracks: Track[]) => tracks.map(({ id }) => id);
const inbox = () => ids(view().state.inbox);
const deckIds = () => view().state.deck!.map((card) => card.track.id);
const topCard = () => view().state.deck?.[topOf(view().state.deck!)]?.track;
const tick = () => new Promise<void>((resolve) => setImmediate(resolve));
const keep = (id: number): Action => ({ type: 'keep', track: SONGS[id] });
const undo = (trackId: number): Action => ({ type: 'undoSwipe', trackId });

const online = (deliver: () => Reply) => deliver();
const offline = () => Promise.reject(new TypeError('Network request failed'));

/** Hold back every answer until the test wants it. The server has got the request already. */
function holdAnswers() {
  let release = () => {};
  const released = new Promise<void>((resolve) => (release = resolve));
  network = async (deliver) => {
    const reply = deliver();
    await released;
    return reply;
  };
  return () => {
    network = online;
    release();
  };
}

beforeEach(() => {
  // Without the timeout of a request, which would wait for the answers that never come.
  jest.useFakeTimers({ doNotFake: ['setImmediate', 'nextTick', 'queueMicrotask'] });
  mockDatabase = openTestDatabase();
  mockKeychain = { session: JSON.stringify(login(USER)) };
  server = newServer();
  sent = [];
  network = online;
  restart();
});

/** Random numbers that are the same in every run, so a failure can be repeated. */
function randomFrom(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 2 ** 32;
  };
}

test('whatever fails and whenever the app dies, phone and server end up the same', async () => {
  for (let seed = 1; seed <= 150; seed++) {
    const random = randomFrom(seed);
    const pick = <T>(list: T[]): T => list[Math.floor(random() * list.length)];
    mockDatabase = openTestDatabase();
    server = newServer();
    const ideal = newServer(); // gets every action at once and in order
    network = async (deliver) => {
      for (let wait = random() * 4; wait > 1; wait--) await tick();
      const luck = random();
      if (luck < 0.1) throw new TypeError('The request got lost');
      if (luck < 0.2) return { status: 503 };
      const reply = deliver();
      await tick();
      if (luck < 0.3) throw new TypeError('The answer got lost');
      return reply;
    };
    restart();

    /** Few songs and crates, so that the actions get in each other's way. */
    function nextAction(): Action {
      const track = pick(SONGS.slice(0, 8));
      const crateId = pick(['a', 'b', 'c']);
      return pick<Action>([
        { type: 'keep', track },
        { type: 'keep', track },
        { type: 'skip', track },
        { type: 'undoSwipe', trackId: track.id },
        { type: 'saveCrate', crateId, name: `Crate ${Math.floor(random() * 100)}` },
        { type: 'deleteCrate', crateId },
        { type: 'addToCrate', crateId, track },
        { type: 'addToCrate', crateId, track },
        { type: 'removeFromCrate', crateId, trackId: track.id },
      ]);
    }

    /** What the screens show at any moment is already what the server will have in the end. */
    function checkScreen() {
      const { state } = view();
      expect({ seed, inbox: inbox().sort(), crates: state.crates }).toEqual({
        seed,
        inbox: ids(ideal.read('inbox') as Track[]).sort(),
        crates: ideal.read('crates'),
      });
    }

    for (let step = 0; step < 40; step++) {
      if (random() < 0.6) {
        const action = nextAction();
        const { method, path, body } = requestFor(action);
        ideal.handle(method, path, body as never);
        phone.act(action);
      } else if (random() < 0.15) restart();
      else if (!topCard()) phone.askForDeck();
      else phone.sync();
      checkScreen();
      await (random() < 0.2 ? phone.sync() : tick());
      checkScreen();
    }

    network = online;
    await phone.sync();
    checkScreen();
    expect({ seed, unsent: view().unsent, inbox: view().state.inbox }).toEqual({
      seed,
      unsent: 0,
      inbox: ideal.read('inbox'), // now also in the same order
    });
    for (const table of ['inbox', 'crates', 'discover'])
      expect(server.read(table)).toEqual(ideal.read(table));
  }
}, 60_000);

test('without network everything is saved, and sent in order after a restart', async () => {
  await phone.sync();
  network = offline;
  phone.act(keep(0));
  phone.act({ type: 'saveCrate', crateId: 'a', name: 'Warm-up' });
  phone.act({ type: 'addToCrate', crateId: 'a', track: SONGS[0] });
  await phone.sync();
  expect(view()).toMatchObject({ unsent: 3, offline: true });
  restart();
  expect(view().state.crates[0].tracks).toEqual([SONGS[0]]);
  expect(topCard()).toEqual(SONGS[1]);
  network = online;
  await phone.sync();
  expect(sent).toEqual(['PUT /swipes/0', 'PUT /crates/a', 'PUT /crates/a/tracks/0']);
  expect(view()).toMatchObject({ unsent: 0, offline: false });
});

test('a change made during a sync is sent after it and never disappears from the screen', async () => {
  const release = holdAnswers();
  phone.act(keep(0));
  await tick();
  phone.act(keep(1));
  expect(sent).toEqual(['PUT /swipes/0']); // one request at a time
  release();
  await phone.sync();
  expect(sent).toEqual(['PUT /swipes/0', 'PUT /swipes/1']);
  expect(inbox()).toEqual([0, 1]);
});

describe('undo in a crate with songs', () => {
  const songs = [5, 3, 8, 1];
  const crate = () => view().state.crates.find(({ id }) => id === 'a');
  const onServer = () => (server.read('crates') as Crate[]).map((c) => [c.name, ids(c.tracks)]);
  let crates: typeof Crates;

  beforeEach(async () => {
    crates = jest.requireActual('./crates');
    phone.act(...[1, 3].map(keep));
    phone.act({ type: 'saveCrate', crateId: 'a', name: 'Warm-up' });
    phone.act(
      ...songs.map((id) => ({ type: 'addToCrate', crateId: 'a', track: SONGS[id] }) as const),
    );
    await phone.sync();
  });

  test.each([
    ['after the server has deleted it', online],
    ['without network', offline],
  ])('a deleted crate comes back with its songs in order, %s', async (_, connection) => {
    network = connection;
    crates.deleteCrate(crate()!);
    await phone.sync();
    expect(crate()).toBeUndefined();
    expect(server.read('crates')).toHaveLength(connection === online ? 0 : 1);
    expect(inbox().sort()).toEqual([1, 3]); // the liked ones wait again

    phone.act(...crates.restoreCrate(crates.takeDeleted()!));
    expect(ids(crate()!.tracks)).toEqual(songs);
    expect(inbox()).toEqual([]);
    network = online;
    await phone.sync();
    expect(onServer()).toEqual([['Warm-up', songs]]);
    expect(crate()).toMatchObject({ id: 'a', name: 'Warm-up' });
    expect(ids(crate()!.tracks)).toEqual(songs);
    expect(crates.takeDeleted()).toBeNull();
  });

  test('many actions at once are all saved, and sending them changes nothing on the screen', async () => {
    network = offline;
    phone.act(...SONGS.map((track) => ({ type: 'addToCrate', crateId: 'a', track }) as const), {
      type: 'removeFromCrate',
      crateId: 'a',
      trackId: 0,
    });
    expect(view().unsent).toBe(SONGS.length + 1);
    const { state } = view();
    restart();
    expect(view().state.crates).toEqual(state.crates);
    network = online;
    await phone.sync();
    expect(view().state.crates).toEqual(state.crates);
    expect(view().unsent).toBe(0);
  });
});

test('a refused action is dropped and the next ones are sent', async () => {
  await phone.sync();
  network = (deliver) => {
    const reply = deliver();
    return sent.at(-1) === 'PUT /swipes/0'
      ? { status: 404, body: { detail: 'Track not found' } }
      : reply;
  };
  phone.act({ type: 'addToCrate', crateId: 'gone', track: SONGS[3] });
  phone.act(keep(0));
  phone.act(keep(1));
  await phone.sync();
  expect(view().unsent).toBe(0);
  expect(deckIds()).toEqual([1, 2, 3, 4, 5]); // the song that is gone doesn't come back
  expect(topCard()).toEqual(SONGS[2]);
});

describe('a refused change', () => {
  let alert: jest.SpyInstance;
  beforeEach(async () => {
    alert = jest.spyOn(jest.requireActual('react-native').Alert, 'alert').mockImplementation();
    await phone.sync();
  });

  test('that loses something is told once, with the first reason', async () => {
    network = offline;
    phone.act(keep(0), keep(1), { type: 'saveCrate', crateId: 'a', name: 'Warm-up' });
    phone.act({ type: 'addToCrate', crateId: 'a', track: SONGS[0] });
    phone.act({ type: 'addToCrate', crateId: 'a', track: SONGS[1] });
    await phone.sync();
    network = (deliver) => {
      const reply = deliver();
      if (sent.at(-1) !== 'PUT /crates/a') return reply;
      server.handle('DELETE', '/crates/a');
      return { status: 409, body: { detail: 'You can have at most 50 crates' } };
    };
    await phone.sync();
    expect(view().unsent).toBe(0);
    expect(inbox()).toEqual([0, 1]); // as the message says
    expect(alert).toHaveBeenCalledTimes(1);
    expect(alert).toHaveBeenCalledWith(
      'Not everything was saved',
      expect.stringContaining('You can have at most 50 crates'),
    );
    await phone.sync();
    expect(alert).toHaveBeenCalledTimes(1);
  });

  test('is told also when the network goes away right after it', async () => {
    network = (deliver) => {
      const reply = deliver();
      network = offline;
      return reply;
    };
    phone.act({ type: 'addToCrate', crateId: 'gone', track: SONGS[0] });
    await phone.sync();
    expect(alert).toHaveBeenCalledTimes(1);
  });

  test('is not told when nothing is lost', async () => {
    network = (deliver) => {
      deliver();
      return { status: 404, body: { detail: 'Track not found' } };
    };
    phone.act({ type: 'skip', track: SONGS[0] });
    await phone.sync();
    expect(sent).toEqual(['PUT /swipes/0']);
    expect(alert).not.toHaveBeenCalled();
  });
});

test.each([429, 503])('after a %i the action is kept and sent again', async (status) => {
  network = () => ({ status, body: { detail: 'Try again later' } });
  phone.act(keep(0));
  await phone.sync();
  expect(view()).toMatchObject({ unsent: 1, offline: true });
  network = online;
  await phone.sync();
  expect(sent).toEqual(['PUT /swipes/0']);
});

test.each([200, 403, 404])(
  'a %i from the login page of a hotel Wi-Fi changes nothing',
  async (status) => {
    network = () => ({ status, body: '<html>' });
    phone.act(keep(0));
    await phone.sync();
    expect(view()).toMatchObject({ unsent: 1, offline: true });
  },
);

test('when the phone is full, a change is not made and the user hears of it', async () => {
  await phone.sync();
  const log = jest.spyOn(console, 'error').mockImplementation();
  const alert = jest.spyOn(jest.requireActual('react-native').Alert, 'alert').mockImplementation();
  const before = view();
  const full = jest.spyOn(mockDatabase, 'withTransactionSync').mockImplementation(() => {
    throw new Error('database or disk is full');
  });
  expect(phone.act(keep(0), keep(1))).toBe(false);
  expect(view()).toBe(before);
  expect(alert).toHaveBeenCalledTimes(1);
  full.mockRestore();
  log.mockRestore();
  expect(phone.act(keep(0))).toBe(true);
  await phone.sync();
  expect(sent).toEqual(['PUT /swipes/0']);
});

test('when the phone is full, a sync ends, and the next one makes up for it', async () => {
  network = offline;
  await phone.sync();
  expect(view().offline).toBe(true);
  network = online;
  const log = jest.spyOn(console, 'error').mockImplementation();
  phone.act(keep(0));
  const full = jest.spyOn(mockDatabase, 'withTransactionSync').mockImplementation(() => {
    throw new Error('database or disk is full');
  });
  await phone.sync();
  expect(view().unsent).toBe(1); // the server has it, but the phone could not write that down
  expect(view().offline).toBe(false); // because the server did answer
  expect(log).toHaveBeenCalled();
  full.mockRestore();
  log.mockRestore();
  await phone.sync();
  expect(view().unsent).toBe(0);
  expect(inbox()).toEqual([0]);
});

test('logging out works when the phone is full', async () => {
  await phone.sync();
  const log = jest.spyOn(console, 'error').mockImplementation();
  const full = jest.spyOn(mockDatabase, 'withTransactionSync').mockImplementation(() => {
    throw new Error('database or disk is full');
  });
  phone.logOut();
  expect(session.getSession()).toBeNull();
  full.mockRestore();
  log.mockRestore();
});

test('when the login ends, the changes wait for the same user and nobody else', async () => {
  network = () => ({ status: 401, body: { detail: 'Please log in' } });
  phone.act(keep(0));
  await phone.sync();
  expect(session.getSession()).toBeNull();
  expect(session.hasEnded()).toBe(true); // the login page says why it is there
  network = online;

  session.setSession(login(OTHER_USER));
  await phone.sync();
  expect(view().unsent).toBe(0);
  expect(sent).toEqual([]);

  session.setSession(login(USER));
  expect(view().unsent).toBe(1);
  await phone.sync();
  expect(sent).toEqual(['PUT /swipes/0']);
  phone.logOut();
  expect(session.hasEnded()).toBe(false);
});

test('logging out during a sync deletes everything, and the late answer changes nothing', async () => {
  await phone.sync();
  const release = holdAnswers();
  phone.act(keep(0));
  phone.act(keep(1));
  const syncing = phone.sync();
  await tick();
  phone.logOut();
  session.setSession(login(USER)); // the same user, very quickly
  release();
  expect(view()).toMatchObject({ unsent: 0, state: { deck: null } });
  await syncing;
  expect(sent).toEqual(['PUT /swipes/0']);
  expect(inbox()).toEqual([0]); // what the server has got
  restart();
  expect(inbox()).toEqual([0]);
});

test('logging out while the songs are on their way leaves nothing behind', async () => {
  const release = holdAnswers();
  const syncing = phone.sync();
  await tick();
  phone.logOut();
  release();
  await syncing;
  session.setSession(login(USER));
  expect(view().state.deck).toBeNull();
});

test('new songs come only at the first start and when the user asks', async () => {
  await phone.sync();
  expect(deckIds()).toEqual([0, 1, 2, 3, 4, 5]);
  for (let id = 0; id < DECK; id++) phone.act({ type: 'skip', track: SONGS[id] });
  await phone.sync();
  restart();
  await phone.sync();
  expect(topCard()).toBeUndefined();
  await phone.askForDeck();
  expect(deckIds()).toEqual([6, 7, 8, 9, 10, 11]);
});

test('asking for songs without network brings them when the network is back', async () => {
  network = offline;
  await phone.sync();
  expect(view()).toMatchObject({ wantsDeck: true, offline: true, state: { deck: null } });
  network = online;
  await phone.sync();
  expect(view().wantsDeck).toBe(false);
  expect(deckIds()).toHaveLength(DECK);
});

test('a new deck does not replace a card that came back meanwhile', async () => {
  await phone.sync();
  for (let id = 0; id < DECK; id++) phone.act(keep(id));
  await phone.sync();
  const release = holdAnswers();
  const asking = phone.askForDeck();
  await tick();
  phone.act(undo(5));
  release();
  await asking;
  expect(topCard()).toEqual(SONGS[5]);
  expect(inbox()).toEqual([0, 1, 2, 3, 4]);
});

test('a new deck leaves out a song that was decided while it was on its way', async () => {
  const release = holdAnswers();
  const syncing = phone.sync();
  await tick();
  phone.act(keep(2)); // for example from another list of songs
  release();
  await syncing;
  expect(deckIds()).toEqual([0, 1, 3, 4, 5]);
});
