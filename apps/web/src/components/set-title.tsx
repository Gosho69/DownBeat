'use client';

import { useEffect, useRef, useState } from 'react';
import { Button } from './button';
import { INPUT } from './field';

type Props = {
  name: string;
  onRename: (name: string) => void;
  children: React.ReactNode; // more buttons, next to Rename
};

/** The name of a set as the title of its page, and the form to change it. */
export function SetTitle({ name, onRename, children }: Props) {
  const [editing, setEditing] = useState(false);
  const rename = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);

  // The form and the title replace each other, so the focus has to go along.
  const wasEditing = useRef(false);
  useEffect(() => {
    if (editing) input.current!.select();
    else if (wasEditing.current) rename.current!.focus();
    wasEditing.current = editing;
  }, [editing]);

  function save(event: React.FormEvent) {
    event.preventDefault();
    const next = input.current!.value.trim();
    if (next && next !== name) onRename(next);
    setEditing(false);
  }

  if (editing) {
    return (
      <form onSubmit={save} className="flex min-w-0 flex-1 flex-wrap gap-3">
        <input
          ref={input}
          aria-label="Name of the set"
          defaultValue={name}
          maxLength={60}
          onKeyDown={(event) => event.key === 'Escape' && setEditing(false)}
          className={`${INPUT} max-w-md min-w-0 flex-1 basis-60`}
        />
        <Button type="submit">Save</Button>
        <Button onClick={() => setEditing(false)}>Cancel</Button>
      </form>
    );
  }
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-7 gap-y-1">
      <h1 className="min-w-0 font-display text-display font-black tracking-[-0.02em] break-words sm:text-display-xl">
        {name}
      </h1>
      <div className="-ml-3 flex">
        <button
          ref={rename}
          type="button"
          onClick={() => setEditing(true)}
          className={QUIET_BUTTON}
        >
          Rename
        </button>
        {children}
      </div>
    </div>
  );
}

const QUIET_BUTTON = 'h-11 rounded-md px-3 font-semibold text-muted hover:text-text';

/** A set can't be brought back, so this takes a second click. Going elsewhere takes it back. */
export function DeleteButton({ onDelete }: { onDelete: () => void }) {
  const [sure, setSure] = useState(false);
  return (
    <button
      type="button"
      onBlur={() => setSure(false)}
      // Holding Enter clicks again and again. Only the first one counts.
      onKeyDown={(event) => event.key === 'Enter' && event.repeat && event.preventDefault()}
      onClick={(event) => {
        if (event.detail > 1) return; // the second click of a double-click is no answer
        if (sure) return onDelete();
        event.currentTarget.focus(); // Safari doesn't on a click, and then there is no blur
        setSure(true);
      }}
      className={`${QUIET_BUTTON} ${sure ? 'text-danger! hover:text-danger' : ''}`}
    >
      {sure ? 'Delete for good' : 'Delete'}
    </button>
  );
}
