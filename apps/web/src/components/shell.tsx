'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect } from 'react';
import { logout as sendLogout } from '@/lib/api';
import { endSession, meQuery } from '@/lib/queries';
import { ErrorNote } from './error-note';
import { LibraryIcon, LogOutIcon } from './icons';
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
  if (!me.data) return null; // a moment, until we know who this is

  return (
    <UploadProvider>
      <div className="flex flex-1 flex-col lg:flex-row">
        <Sidebar email={me.data.email} atLibrary={pathname === '/library'} logout={logout} />
        <main className="min-w-0 flex-1 px-4 py-6 sm:p-10">
          <div className="mx-auto max-w-[1200px]">{children}</div>
        </main>
      </div>
    </UploadProvider>
  );
}

type SidebarProps = {
  email: string;
  atLibrary: boolean;
  logout: { mutate: () => void; isPending: boolean; isError: boolean };
};

function Sidebar({ email, atLibrary, logout }: SidebarProps) {
  return (
    <header className="flex flex-wrap items-center gap-x-2 border-b border-card-edge bg-sidebar px-4 py-2 sm:px-10 lg:sticky lg:top-0 lg:h-dvh lg:w-64 lg:flex-col lg:flex-nowrap lg:items-stretch lg:border-r lg:border-b-0 lg:p-4">
      <Link
        href="/library"
        className="mr-auto flex h-11 items-center rounded-md px-1 lg:mr-0 lg:mb-6 lg:px-3"
      >
        <Logo />
      </Link>
      {/* On a phone the logo is the way to the library. */}
      <nav aria-label="Main" className="hidden sm:block">
        <Link
          href="/library"
          aria-current={atLibrary ? 'page' : 'true'}
          className="relative flex h-11 items-center gap-3 rounded-md border border-card-edge bg-paper px-3 font-semibold shadow-card before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:rounded-r-sm before:bg-main-strong"
        >
          <LibraryIcon />
          Library
        </Link>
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
