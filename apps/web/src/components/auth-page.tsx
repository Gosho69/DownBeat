'use client';

import { useMutation, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useRef } from 'react';
import { postJson } from '@/lib/api';
import { safeNext } from '@/lib/format';
import { meQuery } from '@/lib/queries';
import { Button } from './button';
import { ErrorNote } from './error-note';
import { Field } from './field';
import { Logo } from './logo';

const TEXT = {
  login: {
    title: 'Log in',
    busy: 'Logging in',
    question: 'No account yet?',
    link: 'Create one',
    href: '/register',
  },
  register: {
    title: 'Create account',
    busy: 'Creating account',
    question: 'Already have an account?',
    link: 'Log in',
    href: '/login',
  },
};

export function AuthPage({ mode }: { mode: keyof typeof TEXT }) {
  const text = TEXT[mode];
  const router = useRouter();
  const client = useQueryClient();
  // A ref changes at once. submit.isPending would still be false for a very quick second Enter.
  const sending = useRef(false);
  const registered = useRef(''); // the email, if only the login after it went wrong
  const submit = useMutation({
    mutationFn: async (account: { email: string; password: string }) => {
      if (mode === 'register' && registered.current !== account.email) {
        await postJson('/auth/register', account);
        registered.current = account.email;
      }
      await postJson('/auth/login', account); // sets the login cookies
      // Without this check, a browser that drops them comes back here and nobody knows why.
      if ((await client.fetchQuery({ ...meQuery, staleTime: 0 })) === null) {
        throw new Error('Your browser did not save the login. Allow cookies and log in again.');
      }
    },
    onError: () => {
      sending.current = false;
    },
    onSuccess: () => {
      client.clear(); // nothing of the previous user may stay on the screen
      router.replace(safeNext(new URLSearchParams(window.location.search).get('next')));
    },
  });

  function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending.current) return;
    sending.current = true;
    const form = new FormData(event.currentTarget);
    submit.mutate({ email: String(form.get('email')), password: String(form.get('password')) });
  }

  // Also busy after a good answer, until the next page is there.
  const busy = submit.isPending || submit.isSuccess;

  return (
    <div className="flex flex-1">
      <main className="flex w-full flex-col p-6 sm:p-10 lg:w-1/2">
        <Logo />
        <div className="my-auto w-full max-w-[400px] py-12 lg:mx-auto">
          <h1 className="font-display text-display-xl font-black tracking-[-0.02em]">
            {text.title}
          </h1>
          {/* "post": if someone is quicker than our script, the browser sends the form itself, and
              its default would put the password in the address. */}
          <form method="post" onSubmit={onSubmit} className="mt-8 flex flex-col gap-5">
            <Field
              id="email"
              name="email"
              label="Email"
              type="email"
              autoComplete="email"
              required
            />
            <Field
              id="password"
              name="password"
              label="Password"
              type="password"
              required
              maxLength={128}
              {...(mode === 'register'
                ? { minLength: 8, autoComplete: 'new-password', hint: 'At least 8 characters' }
                : { autoComplete: 'current-password' })}
            />
            {submit.isError && <ErrorNote message={submit.error.message} />}
            <Button type="submit" kind="primary" disabled={busy} className="mt-1">
              {busy ? text.busy : text.title}
            </Button>
          </form>
          <p className="mt-6 text-muted">
            {text.question}{' '}
            <Suspense>
              <OtherLink href={text.href} label={text.link} />
            </Suspense>
          </p>
        </div>
      </main>
      <BarOfFour />
    </div>
  );
}

/** Takes ?next= along, so that a new user also lands on the page they wanted. In Suspense,
    because the address is only known in the browser. */
function OtherLink({ href, label }: { href: string; label: string }) {
  const query = useSearchParams().toString();
  return (
    <Link
      href={query ? `${href}?${query}` : href}
      className="inline-flex min-h-11 items-center font-semibold text-main-strong underline underline-offset-4 hover:text-main-strong-hover"
    >
      {label}
    </Link>
  );
}

/** The logo as large as the window: four beats standing on the bottom edge. */
function BarOfFour() {
  return (
    <div
      aria-hidden="true"
      className="hidden w-1/2 items-end gap-[6%] border-l border-console-rule bg-console px-[9%] lg:flex"
    >
      <div className="h-[82%] w-[31%] bg-main" />
      <div className="h-[30%] flex-1 bg-text" />
      <div className="h-[30%] flex-1 bg-text" />
      <div className="h-[30%] flex-1 bg-text" />
    </div>
  );
}
