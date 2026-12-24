import type { Metadata } from 'next';
import { Suspense } from 'react';
import { Library } from '@/components/library';

export const metadata: Metadata = { title: 'Library' };

export default function Page() {
  // The search is read from the URL, which is only known in the browser.
  return (
    <Suspense>
      <Library />
    </Suspense>
  );
}
