'use client';

import { useEffect, useRef, useState } from 'react';
import { Button } from './button';

const PAGE = 20; // the most that Spotify allows in one list

type Props<T> = { items: T[]; children: (item: T) => React.ReactNode }; // children make one <li>

/** A list that shows 20 items, and 20 more with each click. */
export function PagedList<T>({ items, children }: Props<T>) {
  const [shown, setShown] = useState(PAGE);
  const list = useRef<HTMLUListElement>(null);

  // The button moves down or goes away, so the focus goes to the first new item.
  useEffect(() => {
    if (shown === PAGE) return;
    const firstNew = list.current!.children[shown - PAGE] as HTMLElement;
    firstNew.tabIndex = -1; // makes it possible to focus an <li>
    firstNew.focus({ preventScroll: true });
  }, [shown]);

  return (
    <>
      {/* The focus ring goes inside the row, because the card cuts off what is outside. */}
      <ul ref={list} className="*:-outline-offset-3">
        {items.slice(0, shown).map(children)}
      </ul>
      {items.length > shown && (
        <div className="flex justify-center border-t border-rule p-3">
          <Button onClick={() => setShown(shown + PAGE)}>Show more</Button>
        </div>
      )}
    </>
  );
}
