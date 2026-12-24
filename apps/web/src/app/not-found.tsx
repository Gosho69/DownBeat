import Link from 'next/link';
import { Logo } from '@/components/logo';
import { buttonStyle } from '@/components/button';

export default function NotFound() {
  return (
    <main className="flex flex-1 flex-col items-start justify-center gap-6 p-6 sm:p-16">
      <Logo />
      <h1 className="font-display text-display-xl font-black">This page does not exist</h1>
      <Link href="/library" className={buttonStyle('primary')}>
        Go to your library
      </Link>
    </main>
  );
}
