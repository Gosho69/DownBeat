'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect } from 'react';
import { logout as sendLogout } from '@/lib/api';
import { endSession, meQuery } from '@/lib/queries';
import { ErrorNote } from './error-note';
import { ConnectionsIcon, LibraryIcon, LogOutIcon, SetsIcon, StudioIcon } from './icons';
import { Logo } from './logo';
import { UploadProvider } from './upload-provider';

/** The sidebar around every page, and the one place that sends guests to the login page. */
export function Shell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const client = useQueryClient();
  const me = useQuery(meQuery);
  const isGuest = me.data === null;
  const logout = useMutation({
    mutationFn: sendLogout,
    onSuccess: async () => {
      await client.cancelQueries(); // a late answer must not bring the user back
      endSession(client);
    },
  });
  const loggedOut = logout.isSuccess;

  useEffect(() => {
    if (!isGuest) return;
    const loginUrl = `/login?next=${encodeURIComponent(pathname + window.location.search)}`;
    // Someone whose login expired comes back to the same page. After "Log out" the next person
    // may be someone else.
    router.replace(loggedOut ? '/login' : loginUrl);
  }, [isGuest, loggedOut, pathname, router]);

  if (me.isError && me.data === undefined) {
    return (
      <main className="p-6 sm:p-10">
        <ErrorNote message={me.error.message} onRetry={() => me.refetch()} />
      </main>
    );
  }
  // A moment, until we know who this is.
  if (!me.data) return <main className="p-6 text-muted sm:p-10">Loading</main>;

  return (
    <UploadProvider>
      <div className="flex flex-1 flex-col lg:flex-row">
        <Sidebar email={me.data.email} pathname={pathname} logout={logout} />
        <main className="min-w-0 flex-1 px-4 py-6 sm:p-10">
          <div className="mx-auto max-w-[1200px]">{children}</div>
        </main>
      </div>
    </UploadProvider>
  );
}

// `inside` are the pages that belong to each one, like a song to the library.
const PAGES = [
  { href: '/library', name: 'Library', icon: LibraryIcon, inside: /^\/(library|tracks)\b/ },
  { href: '/studio', name: 'Studio', icon: StudioIcon, inside: /^\/studio\b/ },
  { href: '/sets', name: 'Sets', icon: SetsIcon, inside: /^\/sets\b/ },
  {
    href: '/connections',
    name: 'Connections',
    icon: ConnectionsIcon,
    inside: /^\/connections\b/,
  },
];

type SidebarProps = {
  email: string;
  pathname: string;
  logout: { mutate: () => void; isPending: boolean; isError: boolean };
};

function Sidebar({ email, pathname, logout }: SidebarProps) {
  return (
    <header className="flex flex-wrap items-center gap-x-2 border-b border-card-edge bg-sidebar px-4 py-2 sm:px-10 lg:sticky lg:top-0 lg:h-dvh lg:w-64 lg:flex-col lg:flex-nowrap lg:items-stretch lg:border-r lg:border-b-0 lg:p-4">
      <Link
        href="/library"
        className="mr-auto flex h-11 items-center rounded-md px-1 lg:mr-0 lg:mb-6 lg:px-3"
      >
        <Logo />
      </Link>
      {/* On a phone the pages get a line of their own under the logo, with the icon above the name.
          The columns are as wide as their names, because "Connections" needs more than a quarter. */}
      <nav
        aria-label="Main"
        className="order-last grid w-full grid-cols-[repeat(4,auto)] gap-1 md:order-none md:flex md:w-auto lg:flex-col lg:gap-1"
      >
        {PAGES.map(({ href, name, icon: PageIcon, inside }) => (
          <Link
            key={href}
            href={href}
            aria-current={pathname === href ? 'page' : inside.test(pathname) ? 'true' : undefined}
            className="relative flex h-14 flex-col items-center justify-center gap-0.5 rounded-md border border-transparent px-1.5 text-label md:h-11 md:flex-row md:justify-start md:gap-2 md:px-2 md:text-body lg:gap-3 lg:px-3 before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:rounded-r-sm hover:bg-raised aria-[current]:border-card-edge aria-[current]:bg-paper aria-[current]:font-semibold aria-[current]:shadow-card aria-[current]:before:bg-main-strong"
          >
            <PageIcon />
            {name}
          </Link>
        ))}
      </nav>
      <div className="lg:mt-auto">
        <p className="hidden truncate px-3 text-muted lg:block" title={email}>
          {email}
        </p>
        <button
          type="button"
          onClick={() => logout.mutate()}
          disabled={logout.isPending}
          className="flex h-11 w-full items-center gap-3 rounded-md px-3 font-medium hover:bg-raised"
        >
          <LogOutIcon />
          Log out
        </button>
        {logout.isError && <ErrorNote message="Could not log out. Try again." />}
      </div>
    </header>
  );
}
