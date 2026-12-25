import type { Metadata } from 'next';
import { Suspense } from 'react';
import { Studio } from '@/components/studio';

export const metadata: Metadata = { title: 'Studio' };

export default function Page() {
  // The two songs are read from the URL, which is only known in the browser.
  return (
    <Suspense>
      <Studio />
    </Suspense>
  );
}
