'use client';

import { useMutation, useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useRef } from 'react';
import type { Mix } from '@downbeat/shared';
import { ApiError } from '@/lib/api';
import { plansFit } from '@/lib/blend';
import { asSentence, studioUrl } from '@/lib/format';
import { analysisQuery, createMix, mixQuery } from '@/lib/queries';
import { Button, buttonStyle } from './button';
import { ErrorNote } from './error-note';
import { AlertIcon, ArrowLeftIcon, ClockIcon, SpinnerIcon } from './icons';
import { MixStudio } from './mix-studio';
import { Numbers } from './numbers';

const STATUS_TEXT: Record<string, string> = {
  queued: 'Waiting',
  mixing: 'Making five mixes',
  failed: 'Failed',
  ready: 'The mixes are ready',
};

export function MixPage({ id }: { id: number }) {
  const mixResult = useQuery(mixQuery(id));
  let mix = mixResult.data;
  const isReady = mix?.status === 'ready';
  const a = useQuery({ ...analysisQuery(mix?.a.id ?? 0), enabled: isReady });
  const b = useQuery({ ...analysisQuery(mix?.b.id ?? 0), enabled: isReady });
  if (mix?.plans && a.data && b.data && !plansFit(mix.plans, a.data, b.data)) {
    const error = 'A song was analysed again, so this mix no longer fits it';
    mix = { ...mix, status: 'failed', error, plans: null };
  }

  const failed = [mixResult, a, b].find((query) => query.isError && !query.data);
  const isLoading = !failed && (!mix || (isReady && !(a.data && b.data)));
  let status = 'Loading';
  if (failed)
    status = ''; // the error is announced by itself
  else if (mix && !isLoading) status = STATUS_TEXT[mix.status];

  return (
    <>
      <title>{`${mix ? `${mix.a.title} to ${mix.b.title}` : 'Mix'} - DownBeat`}</title>
      {/* Always here, because screen readers only announce changes inside an element they know. */}
      <p role="status" className="sr-only">
        {status}
      </p>
      <Link
        href="/studio"
        className="-ml-1 inline-flex h-11 items-center gap-2 rounded-md px-1 font-medium text-muted hover:text-text"
      >
        <ArrowLeftIcon />
        Studio
      </Link>
      {mix && <Heading mix={mix} />}
      <div className="mt-6">
        {failed &&
          (isMissing(mixResult.error) ? (
            <h1 className="font-display text-display font-extrabold">This mix does not exist</h1>
          ) : (
            <ErrorNote message={failed.error!.message} onRetry={() => failed.refetch()} />
          ))}
        {isLoading && <div className="h-120 rounded-xl border border-console-rule bg-console" />}
        {mix && mix.status !== 'ready' && <Unfinished mix={mix} />}
        {mix?.plans && a.data && b.data && (
          <MixStudio mix={mix} plans={mix.plans} a={a.data} b={b.data} />
        )}
      </div>
    </>
  );
}

/** 422: the address has something else than a number, like /studio/abc. */
function isMissing(error: Error | null): boolean {
  return error instanceof ApiError && [404, 422].includes(error.status);
}

function Heading({ mix }: { mix: Mix }) {
  return (
    <>
      <div className="mt-2 flex flex-wrap items-start justify-between gap-4 sm:flex-nowrap">
        <h1 className="min-w-0 font-display text-display font-black tracking-[-0.02em] break-words sm:text-display-xl">
          {mix.a.title} to {mix.b.title}
        </h1>
        <Link href={studioUrl(mix.b.id, mix.a.id)} className={buttonStyle('secondary')}>
          Swap decks
        </Link>
      </div>
      {mix.problems && mix.problems.length > 0 && (
        <p className="mt-4 flex items-start gap-2 text-warning">
          <AlertIcon />
          <span>
            <Numbers text={`These songs are hard to mix: ${mix.problems.join(', ')}.`} />
          </span>
        </p>
      )}
    </>
  );
}

/** A mix that is still being made, or that could not be made. */
function Unfinished({ mix }: { mix: Mix }) {
  const router = useRouter();
  // A ref changes at once. retry.isPending would still be false for a very quick second click.
  const sending = useRef(false);
  const retry = useMutation({
    mutationFn: createMix,
    onError: () => {
      sending.current = false;
    },
  });
  const busy = retry.isPending || retry.isSuccess; // also until the next page is there

  function tryAgain() {
    if (sending.current) return;
    sending.current = true;
    retry.mutate(
      { a: mix.a.id, b: mix.b.id },
      // Passed here and not above, so that nobody is taken away from another page.
      { onSuccess: (next) => router.push(`/studio/${next.id}`) },
    );
  }

  return (
    <div className="rounded-lg border border-card-edge bg-paper p-5 text-title shadow-card">
      <p className="flex items-center gap-2 font-semibold">
        {mix.status === 'queued' && (
          <>
            <ClockIcon className="size-5 text-muted" />
            {STATUS_TEXT.queued}
          </>
        )}
        {mix.status === 'mixing' && (
          <>
            <SpinnerIcon className="size-5 text-main" />
            {STATUS_TEXT.mixing}
          </>
        )}
        {mix.status === 'failed' && (
          <span className="flex items-center gap-2 text-danger">
            <AlertIcon />
            {STATUS_TEXT.failed}
          </span>
        )}
      </p>
      <p className="mt-2 break-words text-muted">
        {mix.status === 'failed'
          ? asSentence(mix.error ?? 'The mix failed')
          : 'The mixes open here as soon as they are ready.'}
      </p>
      {mix.status === 'failed' && (
        <Button
          className="mt-4"
          aria-disabled={busy} // a disabled button would lose the focus
          onClick={tryAgain}
        >
          {busy && <SpinnerIcon />}
          {busy ? 'Sending' : 'Try again'}
        </Button>
      )}
      {retry.isError && (
        <div className="mt-4">
          <ErrorNote message={retry.error.message} />
        </div>
      )}
    </div>
  );
}
