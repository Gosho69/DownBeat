// Changes to a set. The page shows each one at once and the server gets them one after another.

import { MutationObserver, type QueryClient } from '@tanstack/react-query';
import type { DjSet } from '@downbeat/shared';

export const setsKey = ['sets'];
export const setKey = (id: number) => ['set', id];
export const setEditKey = (id: number) => ['edit-set', id];

type Send = () => Promise<DjSet>;

/**
 * Three rules, so that quick clicks never lose a change:
 * 1. `scope` sends a change only when the one before it has its answer.
 * 2. Only the last answer is shown. The others don't know the changes that still wait.
 * 3. When a change fails, the ones behind it were made on top of it, so they are dropped too, and
 *    the page goes back to what the server has.
 * The page must not load the set while a change is on its way (see SetPage).
 */
export function createSetEdits(
  client: QueryClient,
  id: number,
  onError: (error: Error | null) => void,
) {
  let saved: DjSet | undefined; // the last thing we know from the server
  let failed = false;
  const running = () => client.isMutating({ mutationKey: setEditKey(id) });

  function show(set: DjSet | undefined) {
    client.cancelQueries({ queryKey: setKey(id) }); // an answer from before would be too old
    client.setQueryData(setKey(id), set);
  }

  const observer = new MutationObserver(client, {
    mutationKey: setEditKey(id),
    scope: { id: `set-${id}` },
    networkMode: 'always', // offline it fails at once, or an unsaved change would look saved
    mutationFn: async (send: Send) => (failed ? null : send()),
    onSuccess: (answer) => {
      if (answer) saved = answer;
      // The one that is just ending still counts.
      if (running() === 1) finish();
    },
    onError: (error) => {
      failed = true;
      onError(error);
      if (running() === 1) finish();
    },
  });

  function finish() {
    show(saved);
    // The failed change may have arrived after all, so look once more.
    if (failed) client.invalidateQueries({ queryKey: setKey(id) });
    failed = false;
    // The list of sets may be on the page by now, and it was loaded before this change.
    client.invalidateQueries({ queryKey: setsKey });
  }

  /** `change` makes the new set for the page, `send` tells the server about it. */
  return function edit(change: (set: DjSet) => DjSet, send: (next: DjSet) => Promise<DjSet>) {
    const before = client.getQueryData<DjSet>(setKey(id));
    if (!before) return;
    if (running() === 0) saved = before;
    onError(null);
    const next = change(before);
    show(next);
    observer.mutate(() => send(next)).catch(() => {}); // onError has it already
  };
}
