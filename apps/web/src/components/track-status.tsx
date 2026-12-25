import { AlertIcon, ClockIcon, SpinnerIcon } from './icons';

/** The state of a song, a mix or a set, in a word. Nothing when it is ready. Announced to screen readers when it changes. */
export function TrackStatus({ status }: { status: string }) {
  return (
    <span role="status" className="flex items-center gap-2 font-semibold whitespace-nowrap">
      {status === 'queued' && (
        <>
          <ClockIcon className="size-5 text-muted" />
          Waiting
        </>
      )}
      {(status === 'analysing' || status === 'mixing' || status === 'rendering') && (
        <>
          <SpinnerIcon className="size-5 text-main" />
          {status === 'analysing' ? 'Analysing' : 'Mixing'}
        </>
      )}
      {status === 'failed' && (
        <span className="flex items-center gap-2 text-danger">
          <AlertIcon />
          Failed
        </span>
      )}
    </span>
  );
}
