// Everything the user can change, each change as a small object. The phone keeps these objects until
// the server has them (see sync.ts), and until then it shows what they do by itself.
import type { Crate as ServerCrate, Track } from '@downbeat/shared';

export type Action =
  | { type: 'keep'; track: Track }
  | { type: 'skip'; track: Track }
  | { type: 'undoSwipe'; trackId: number }
  | { type: 'saveCrate'; crateId: string; name: string } // creates it, or renames it
  | { type: 'deleteCrate'; crateId: string }
  | { type: 'addToCrate'; crateId: string; track: Track }
  | { type: 'removeFromCrate'; crateId: string; trackId: number };

// A crate made offline has no created_at yet. The list is sorted by it, so nobody needs the date.
export type Crate = Pick<ServerCrate, 'id' | 'name' | 'tracks'>;

export type Card = { track: Track; decided: boolean };

export type State = {
  deck: Card[] | null; // the songs to swipe through; null before the first ones were loaded
  inbox: Track[]; // liked, and in none of my crates
  crates: Crate[]; // the oldest first
  // Ids of songs that I like. The server doesn't say it about songs in crates, so this holds only
  // what the phone has seen itself. For any other song that leaves a crate we don't guess: it is
  // back in the inbox after the next sync if it was liked.
  liked: number[];
};

export const EMPTY: State = { deck: null, inbox: [], crates: [], liked: [] };

/** The request that tells the server about an action. Sending it twice does no harm. */
export function requestFor(action: Action): { path: string; method: string; body?: object } {
  switch (action.type) {
    case 'keep':
    case 'skip':
      return {
        path: `/swipes/${action.track.id}`,
        method: 'PUT',
        body: { liked: action.type === 'keep' },
      };
    case 'undoSwipe':
      return { path: `/swipes/${action.trackId}`, method: 'DELETE' };
    case 'saveCrate':
      return { path: `/crates/${action.crateId}`, method: 'PUT', body: { name: action.name } };
    case 'deleteCrate':
      return { path: `/crates/${action.crateId}`, method: 'DELETE' };
    case 'addToCrate':
      return { path: `/crates/${action.crateId}/tracks/${action.track.id}`, method: 'PUT' };
    case 'removeFromCrate':
      return { path: `/crates/${action.crateId}/tracks/${action.trackId}`, method: 'DELETE' };
  }
}

/** What an action changes, by the same rules as backend/src/downbeat/api/discover.py and crates.py. */
export function applyAction(state: State, action: Action): State {
  switch (action.type) {
    case 'keep': {
      const { id } = action.track;
      const liked = [...without(state.liked, id), id];
      return withInbox({ ...state, deck: decide(state.deck, id, true), liked }, [action.track]);
    }
    case 'skip':
    case 'undoSwipe': {
      const id = action.type === 'skip' ? action.track.id : action.trackId;
      const liked = without(state.liked, id);
      return withInbox({ ...state, deck: decide(state.deck, id, action.type === 'skip'), liked });
    }
    case 'saveCrate': {
      const { crateId: id, name } = action;
      const exists = state.crates.some((crate) => crate.id === id);
      const crates = exists
        ? state.crates.map((crate) => (crate.id === id ? { ...crate, name } : crate))
        : [...state.crates, { id, name, tracks: [] }];
      return { ...state, crates };
    }
    case 'deleteCrate': {
      const crates = state.crates.filter((crate) => crate.id !== action.crateId);
      const deleted = state.crates.find((crate) => crate.id === action.crateId);
      return withInbox({ ...state, crates }, deleted?.tracks);
    }
    case 'addToCrate': {
      const { track } = action;
      return withInbox(
        changeTracks(state, action.crateId, (tracks) =>
          tracks.some(({ id }) => id === track.id) ? tracks : [...tracks, track],
        ),
      );
    }
    case 'removeFromCrate': {
      const crate = state.crates.find(({ id }) => id === action.crateId);
      const removed = crate?.tracks.filter(({ id }) => id === action.trackId);
      return withInbox(
        changeTracks(state, action.crateId, (tracks) =>
          tracks.filter(({ id }) => id !== action.trackId),
        ),
        removed,
      );
    }
  }
}

/** The inbox rule: liked and in no crate. `more` are songs that may have to come into the inbox. */
function withInbox(state: State, more: Track[] = []): State {
  const known = new Set(state.inbox.map((track) => track.id));
  const candidates = [...state.inbox, ...more.filter((track) => !known.has(track.id))];
  const filed = new Set(state.crates.flatMap((crate) => crate.tracks.map((track) => track.id)));
  const liked = new Set(state.liked);
  const inbox = candidates.filter(({ id }) => liked.has(id) && !filed.has(id));
  return { ...state, inbox };
}

function changeTracks(state: State, crateId: string, change: (tracks: Track[]) => Track[]): State {
  const crates = state.crates.map((crate) =>
    crate.id === crateId ? { ...crate, tracks: change(crate.tracks) } : crate,
  );
  return { ...state, crates };
}

function decide(deck: State['deck'], trackId: number, decided: boolean): State['deck'] {
  return deck && deck.map((card) => (card.track.id === trackId ? { ...card, decided } : card));
}

const without = (ids: number[], id: number) => ids.filter((other) => other !== id);

/** The place of the card on top. It is the length of the deck when every song is decided. */
export function topOf(deck: Card[]): number {
  const top = deck.findIndex((card) => !card.decided);
  return top === -1 ? deck.length : top;
}
