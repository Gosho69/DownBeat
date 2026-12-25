// What the phone remembers between two starts, in SQLite. See sync.ts for how it is used.
//
// Both tables belong to a user id. When a login ends by itself, the unsent changes wait here until
// the same user is back, and another user never sees or sends them.
import { openDatabaseSync } from 'expo-sqlite';
import { EMPTY, type Action, type State } from './actions';

export type Unsent = { id: number; action: Action };

const db = openDatabaseSync('dig.db');
db.execSync(`
  CREATE TABLE IF NOT EXISTS snapshot (user_id INTEGER PRIMARY KEY, state TEXT NOT NULL);
  -- AUTOINCREMENT: an id is never used again, so deleting a sent action can't hit a newer one.
  CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    action TEXT NOT NULL
  );
`);

export function readSnapshot(userId: number): State {
  const row = db.getFirstSync<{ state: string }>(
    'SELECT state FROM snapshot WHERE user_id = ?',
    userId,
  );
  return row ? JSON.parse(row.state) : EMPTY;
}

export function readOutbox(userId: number): Unsent[] {
  const rows = db.getAllSync<{ id: number; action: string }>(
    'SELECT id, action FROM outbox WHERE user_id = ? ORDER BY id',
    userId,
  );
  return rows.map(({ id, action }) => ({ id, action: JSON.parse(action) }));
}

/** Save all of them or none, and with one write, because a bulk move can be 500 actions. */
export function addToOutbox(userId: number, actions: Action[]): Unsent[] {
  const unsent: Unsent[] = [];
  db.withTransactionSync(() => {
    for (const action of actions) {
      const { lastInsertRowId } = db.runSync(
        'INSERT INTO outbox (user_id, action) VALUES (?, ?)',
        userId,
        JSON.stringify(action),
      );
      unsent.push({ id: lastInsertRowId, action });
    }
  });
  return unsent;
}

/**
 * Save the snapshot and take the action that it now contains out of the outbox. Both or none: if
 * the app dies here, the action is still in the outbox and is sent again.
 */
export function saveSnapshot(userId: number, snapshot: State, done?: Unsent) {
  db.withTransactionSync(() => {
    db.runSync(
      'INSERT OR REPLACE INTO snapshot (user_id, state) VALUES (?, ?)',
      userId,
      JSON.stringify(snapshot),
    );
    if (done) db.runSync('DELETE FROM outbox WHERE id = ?', done.id);
  });
}

export function deleteAll(userId: number) {
  db.withTransactionSync(() => {
    db.runSync('DELETE FROM snapshot WHERE user_id = ?', userId);
    db.runSync('DELETE FROM outbox WHERE user_id = ?', userId);
  });
}
