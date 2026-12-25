// Who is logged in: the user and the tokens. They are saved together in the keychain of the phone,
// so after a restart without network the app still knows whose data it shows.
import type { User } from '@downbeat/shared';
import * as SecureStore from 'expo-secure-store';
import { useSyncExternalStore } from 'react';

export type Session = { accessToken: string; refreshToken: string; user: User };

const KEY = 'session';

let session = readSaved();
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
 * Log in with a session, renew it, or log out with null. This saves at once instead of with a
 * promise, so two changes in a row can never be saved in the wrong order.
 */
export function setSession(next: Session | null) {
  SecureStore.setItem(KEY, JSON.stringify(next)); // logging out writes "null" over the tokens
  session = next;
  listeners.forEach((listener) => listener());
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
