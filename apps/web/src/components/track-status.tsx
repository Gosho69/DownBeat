import type { Track } from '@downbeat/shared';
import { AlertIcon, ClockIcon, SpinnerIcon } from './icons';

/** The state of the analysis, in a word. Announced to screen readers when it changes. */
export function TrackStatus({ status }: { status: Track['status'] }) {
  return (
    <span role="status" className="flex items-center gap-2 font-semibold whitespace-nowrap">
      {status === 'queued' && (
        <>
          <ClockIcon className="size-5 text-muted" />
          Waiting
        </>
      )}
      {status === 'analysing' && (
        <>
          <SpinnerIcon className="size-5 text-main" />
          Analysing
        </>
      )}
      {status === 'failed' && (
        <span className="flex items-center gap-2 text-danger">
          <AlertIcon />
          Failed
        </span>
      )}
      {status === 'ready' && 'Ready'}
    </span>
  );
}
