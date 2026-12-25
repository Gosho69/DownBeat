// Who is logged in: the user and the tokens. They are saved together in the keychain of the phone,
// so after a restart without network the app still knows whose data it shows.
import type { User } from '@downbeat/shared';
import * as SecureStore from 'expo-secure-store';
import { useSyncExternalStore } from 'react';

export type Session = { accessToken: string; refreshToken: string; user: User };

const KEY = 'session';
// A refresh can end while the phone is locked, so the tokens must be writable then. They never
// leave this phone, not even in a backup.
const OPTIONS = { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY };

let session = readSaved();
let ended = false;
const listeners = new Set<() => void>();

function readSaved(): Session | null {
  try {
    return JSON.parse(SecureStore.getItem(KEY) ?? 'null');
  } catch {
    return null; // the phone can't read it any more, so log in again
  }
}

export function getSession(): Session | null {
  return session;
}

/**
 * Log in with a session, renew it, or log out with null. The app always goes on with the new one,
 * also if it can't be saved. `byItself` is for a login that ends without the user asking for it.
 */
export function setSession(next: Session | null, byItself = false) {
  session = next;
  ended = byItself;
  save(next);
  listeners.forEach((listener) => listener());
}

/** Whether the last login ended by itself, so the login page can say why it is there. */
export function hasEnded(): boolean {
  return ended;
}

/** Saves at once instead of with a promise, so two changes can't be saved in the wrong order. */
function save(next: Session | null) {
  try {
    SecureStore.setItem(KEY, JSON.stringify(next), OPTIONS); // logging out writes "null"
  } catch {
    // An older login of the same user is still useful after a restart, but after logging out it must
    // not come back. Deleting can work when writing doesn't, because it needs no encryption.
    if (next === null) SecureStore.deleteItemAsync(KEY).catch(() => {});
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** The session, or null for a guest. The screen is drawn again when it changes. */
export function useSession(): Session | null {
  return useSyncExternalStore(subscribe, getSession, getSession);
}
