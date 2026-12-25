'use client';

import { useEffect, useRef } from 'react';
import { INPUT } from './field';
import { SearchIcon } from './icons';

const TYPING_PAUSE_MS = 300;

type Props = { search: string; onSearch: (search: string) => void };

/** Searches songs. `onSearch` is called when the user stops typing for a moment. */
export function SearchBox({ search, onSearch }: Props) {
  const box = useRef<HTMLInputElement>(null);
  const timer = useRef(0); // 0 when nobody is typing
  useEffect(() => () => window.clearTimeout(timer.current), []);

  // The Library link clears the search in the address, so the box has to follow.
  useEffect(() => {
    if (timer.current === 0 && box.current!.value.trim() !== search) box.current!.value = search;
  }, [search]);

  return (
    <div className="relative flex-1">
      <SearchIcon className="pointer-events-none absolute top-3 left-3 size-5 text-muted" />
      <input
        ref={box}
        type="search"
        aria-label="Search by title or artist"
        placeholder="Title or artist"
        maxLength={200}
        defaultValue={search}
        onChange={(event) => {
          const value = event.target.value.trim();
          window.clearTimeout(timer.current);
          timer.current = window.setTimeout(() => {
            timer.current = 0;
            onSearch(value);
          }, TYPING_PAUSE_MS);
        }}
        className={`${INPUT} pl-10`}
      />
    </div>
  );
}
