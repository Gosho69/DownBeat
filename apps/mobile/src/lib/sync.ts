// The user's songs and crates, with or without network.
//
// The snapshot is the server's last answer. The outbox is the list of my changes that the server
// doesn't have yet. The screens show the snapshot with the outbox applied on top. One sync at a time
// sends the outbox in order and then asks for a new snapshot. A change made meanwhile goes to the end
// of the outbox and stays on top of whatever the server answers, so nothing flickers or gets lost.
import type { Track } from '@downbeat/shared';
import { addNetworkStateListener } from 'expo-network';
import { useEffect, useSyncExternalStore } from 'react';
import { Alert, AppState } from 'react-native';
import {
  applyAction,
  EMPTY,
  requestFor,
  topOf,
  type Action,
  type Crate,
  type State,
} from './actions';
import { api, ApiError, getJson, logout } from './api';
import { getSession } from './session';
import {
  addToOutbox,
  deleteAll,
  readOutbox,
  readSnapshot,
  saveSnapshot,
  type Unsent,
} from './storage';

const RETRY_MS = 30_000;

type View = {
  state: State;
  unsent: number; // changes that the server doesn't have yet
  offline: boolean; // the last sync got no answer
  wantsDeck: boolean; // new songs will come with the next good sync
};

/** Everything of one user, as it is in the database. */
type Library = {
  userId: number;
  snapshot: State;
  outbox: Unsent[];
  offline: boolean;
  wantsDeck: boolean;
  view: View;
};

const GUEST: View = { state: EMPTY, unsent: 0, offline: false, wantsDeck: false };

let library: Library | null = null;
const listeners = new Set<() => void>();

/** The library of whoever is logged in now. A sync compares it to see that it is still the same. */
function current(): Library | null {
  const userId = getSession()?.user.id;
  if (userId === undefined) return null;
  if (library?.userId !== userId) {
    const snapshot = readSnapshot(userId);
    const wantsDeck = snapshot.deck === null;
    library = {
      userId,
      snapshot,
      outbox: readOutbox(userId),
      offline: false,
      wantsDeck,
      view: GUEST,
    };
    library.view = viewOf(library);
  }
  return library;
}

function viewOf({ snapshot, outbox, offline, wantsDeck }: Library): View {
  return { state: withOutbox(snapshot, outbox), unsent: outbox.length, offline, wantsDeck };
}

function withOutbox(state: State, outbox: Unsent[]): State {
  return outbox.reduce((result, { action }) => applyAction(result, action), state);
}

function changed(mine: Library) {
  show(mine, viewOf(mine));
}

function show(mine: Library, view: View) {
  mine.view = view;
  listeners.forEach((listener) => listener());
}

export function getLibrary(): View {
  return current()?.view ?? GUEST;
}

export function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** The user's songs and crates. The screen is drawn again when they change. */
export function useLibrary(): View {
  return useSyncExternalStore(subscribe, getLibrary, getLibrary);
}

/**
 * Do something. It is saved on the phone when this returns, and sent as soon as possible. False if
 * the phone couldn't save it. Then nothing has changed, and the user knows.
 */
export function act(...actions: Action[]): boolean {
  const mine = current();
  if (!mine) return false;
  try {
    mine.outbox = [...mine.outbox, ...addToOutbox(mine.userId, actions)];
  } catch (error) {
    console.error(error);
    Alert.alert(
      'Your change was not saved',
      'Your phone may be full. Make some room and try again.',
    );
    return false;
  }
  // The older changes are in the view already. With hundreds of them, doing all again would be slow.
  const state = actions.reduce(applyAction, mine.view.state);
  show(mine, { ...mine.view, state, unsent: mine.outbox.length });
  sync();
  return true;
}

/** Ask for 50 new songs. The old ones stay until the new ones are here. */
export function askForDeck(): Promise<void> {
  const mine = current();
  if (mine) {
    mine.wantsDeck = true;
    changed(mine);
  }
  return sync();
}

let running: Promise<void> | null = null;
let again = false;

/** Send and fetch. Ends when it is done or when there is no point in going on for now. */
export function sync(): Promise<void> {
  again = true; // a running sync goes round once more, because it may just have failed
  running ??= run();
  return running;
}

async function run() {
  try {
    while (again) {
      again = false;
      await syncOnce();
    }
  } finally {
    running = null;
  }
}

async function syncOnce() {
  const mine = current();
  if (!mine) return;
  let lost: string | undefined; // why the server refused a change that the user made
  try {
    while (mine.outbox.length > 0) {
      const [first] = mine.outbox;
      const refusal = await deliver(first.action);
      if (current() !== mine) return; // logged out while we waited: touch nothing
      mine.snapshot = refusal
        ? withoutCard(mine.snapshot, first.action)
        : applyAction(mine.snapshot, first.action);
      saveSnapshot(mine.userId, mine.snapshot, first);
      mine.outbox = mine.outbox.slice(1);
      if (refusal) {
        // A skipped song that is gone is no loss. Of many refusals the first one is the cause: when
        // a new crate is refused, its songs are refused too.
        if (first.action.type !== 'skip') lost ??= refusal.message;
        changed(mine);
      } else {
        // It only went from the outbox into the snapshot, so the screens show the same as before.
        show(mine, { ...mine.view, unsent: mine.outbox.length });
      }
    }
    // All three at once. Nothing is sent meanwhile, so the answers belong together.
    const [crates, inbox, songs] = await Promise.all([
      getJson<Crate[]>('/crates'),
      getJson<Track[]>('/inbox'),
      mine.wantsDeck ? getJson<Track[]>('/discover?limit=50') : null,
    ]);
    if (current() !== mine) return;
    const filed = new Set(crates.flatMap((crate) => crate.tracks.map(({ id }) => id)));
    const liked = [
      ...inbox.map(({ id }) => id),
      ...mine.snapshot.liked.filter((id) => filed.has(id)),
    ];
    mine.snapshot = { ...mine.snapshot, crates, inbox, liked };
    if (songs) {
      mine.snapshot = withNewDeck(mine, songs);
      mine.wantsDeck = false;
    }
    mine.offline = false;
    saveSnapshot(mine.userId, mine.snapshot);
  } catch (error) {
    // With a 401 the server did answer. The user has to log in again, and everything stays here.
    if (error instanceof ApiError) mine.offline = error.status !== 401;
    else {
      // The server did answer, but the phone can't save, for example because it is full. An action
      // that was sent but is still in the outbox is sent once more by the next sync, which does no
      // harm.
      mine.offline = false;
      console.error(error);
    }
  }
  changed(mine);
  if (lost) {
    Alert.alert(
      'Not everything was saved',
      `The server says “${lost}”. Perhaps you changed your crates on another phone. A song that ` +
        'didn’t get into its crate waits in Organise.',
    );
  }
}

/**
 * Send one action. Returns an error if the server refuses it for good.
 * Throws if it has to be sent again.
 */
async function deliver(action: Action): Promise<ApiError | null> {
  const { path, ...options } = requestFor(action);
  try {
    await api(path, options);
    return null;
  } catch (error) {
    const { status } = error as ApiError;
    if (status >= 400 && status < 500 && status !== 401 && status !== 429) return error as ApiError;
    throw error;
  }
}

/** A song that can't be liked or skipped is gone. Its card must not come back again and again. */
function withoutCard(state: State, action: Action): State {
  if (action.type !== 'keep' && action.type !== 'skip') return state;
  const deck = state.deck && state.deck.filter((card) => card.track.id !== action.track.id);
  return { ...state, deck };
}

function withNewDeck({ snapshot, outbox, view }: Library, songs: Track[]): State {
  // The last card can be back on top by now, because the user undid the swipe.
  const { deck } = view.state;
  if (deck && topOf(deck) < deck.length) return snapshot;
  const cards = songs.map((track) => ({ track, decided: false }));
  // Leave out the songs that were decided meanwhile, which the server didn't know yet.
  const fresh = withOutbox({ ...snapshot, deck: cards }, outbox).deck!;
  return { ...snapshot, deck: fresh.filter((card) => !card.decided) };
}

/** Log out and delete everything of this user, also what was not sent yet. */
export function logOut() {
  const mine = current();
  try {
    if (mine) deleteAll(mine.userId);
  } catch (error) {
    console.error(error); // a full phone can't delete either, but nobody else can see what is left
  }
  library = null;
  logout();
}

/** Keeps the phone and the server together while the app is open. */
export function useSync() {
  useEffect(() => {
    sync();
    const app = AppState.addEventListener('change', (state) => {
      if (state === 'active') sync();
    });
    // Also when the network goes away: that sync fails at once, and the user sees it.
    const network = addNetworkStateListener(() => {
      sync();
    });
    const timer = setInterval(() => {
      const { unsent, offline, wantsDeck } = getLibrary();
      if (unsent > 0 || offline || wantsDeck) sync();
    }, RETRY_MS);
    return () => {
      app.remove();
      network.remove();
      clearInterval(timer);
    };
  }, []);
}
