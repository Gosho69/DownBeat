import Link from 'next/link';
import type { DjSet, Track, Transition } from '@downbeat/shared';
import { fitWord } from '@/lib/blend';
import { asSentence, formatTime } from '@/lib/format';
import { chosenOption, lengthText, MAX_SONGS, optionLabel } from '@/lib/sets';
import { buttonStyle } from './button';
import { ErrorNote } from './error-note';
import { INPUT } from './field';
import { AlertIcon, ArrowDownIcon, ArrowUpIcon, ChevronDownIcon, CloseIcon } from './icons';
import { Numbers } from './numbers';
import type { Preview } from './set-page';
import { TrackStatus } from './track-status';
import { AiTag, FitBadge, PlanButton } from './transition-list';

type PreviewState = Preview & {
  playing: boolean;
  loading: boolean;
  unplayable: boolean;
  error: Error | null;
};

type Props = {
  set: DjSet;
  locked: boolean; // the full mix is being made, so nothing can be changed
  preview: PreviewState | null; // the transition that was played last
  onMove: (song: Track, step: -1 | 1) => void;
  onRemove: (song: Track) => void;
  onChoose: (index: number, number: number | null) => void;
  onTogglePreview: (preview: Preview) => void;
};

/** The songs in their order, and under each one how it goes over into the next. */
export function SetSongs({ set, locked, preview, onMove, onRemove, ...actions }: Props) {
  const songs = set.tracks;
  // The options of an unfinished transition are not known, and all of them have to fit together.
  const allReady = set.transitions.every(({ status }) => status === 'ready');
  // The rules (b0) are not AI, a trained model is.
  const isAi = set.transitions.some((t) => t.options.some(({ scored_by }) => scored_by !== 'b0'));
  return (
    <section className="overflow-hidden rounded-lg border border-card-edge bg-paper shadow-card">
      <div className="flex h-14 items-center gap-2.5 border-b border-rule px-4 sm:px-5">
        <h2 id="set-songs" tabIndex={-1} className="text-title font-semibold">
          Songs and transitions
        </h2>
        {isAi && <AiTag />}
        <span className="ml-auto text-muted">
          <Numbers text={`${songs.length} of ${MAX_SONGS}`} />
        </span>
      </div>
      <ol>
        {songs.map(({ track }, i) => (
          <li key={track.id} className="border-b border-rule last:border-0">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 sm:flex-nowrap sm:px-5">
              <span aria-hidden="true" className="w-6 shrink-0 text-right font-mono text-muted">
                {i + 1}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-title font-semibold">{track.title}</span>
                {track.artist && <span className="block truncate text-muted">{track.artist}</span>}
              </span>
              {/* On a phone the numbers and buttons go under the title. */}
              <span className="flex w-full items-center justify-between gap-x-1 pl-10 sm:w-auto sm:gap-x-4 sm:pl-0">
                <SongNumbers track={track} />
                <span className="-mr-2 flex">
                  <IconButton
                    label={`Move ${track.title} up`}
                    disabled={locked}
                    atEnd={i === 0}
                    onClick={() => onMove(track, -1)}
                  >
                    <ArrowUpIcon />
                  </IconButton>
                  <IconButton
                    label={`Move ${track.title} down`}
                    disabled={locked}
                    atEnd={i === songs.length - 1}
                    onClick={() => onMove(track, 1)}
                  >
                    <ArrowDownIcon />
                  </IconButton>
                  <IconButton
                    id={`remove-${track.id}`}
                    label={`Remove ${track.title}`}
                    disabled={locked}
                    onClick={() => onRemove(track)}
                  >
                    <CloseIcon />
                  </IconButton>
                </span>
              </span>
            </div>
            {i < songs.length - 1 && (
              <TransitionLine
                transition={set.transitions[i]}
                names={`${track.title} to ${songs[i + 1].track.title}`}
                canChoose={allReady && !locked}
                preview={preview}
                onChoose={(number) => actions.onChoose(i, number)}
                onTogglePreview={actions.onTogglePreview}
              />
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}

function SongNumbers({ track }: { track: Track }) {
  if (track.status !== 'ready') return <TrackStatus status={track.status} />;
  return (
    <span className="flex gap-x-2 font-mono text-[14px] tabular-nums sm:gap-x-4 sm:text-right sm:text-data">
      <span className="sm:w-13">
        <span className="sr-only">BPM </span>
        {track.bpm?.toFixed(1)}
      </span>
      <span className="sm:w-9">
        <span className="sr-only">Key </span>
        {track.key_camelot}
      </span>
      <span className="text-muted sm:w-12">
        <span className="sr-only">Time </span>
        {track.duration_s !== null && formatTime(track.duration_s)}
      </span>
    </span>
  );
}

type IconButtonProps = {
  id?: string;
  label: string;
  disabled: boolean;
  atEnd?: boolean; // the song can't go further. Not `disabled`, which would lose the focus.
  onClick: () => void;
  children: React.ReactNode;
};

function IconButton({ id, label, disabled, atEnd = false, onClick, children }: IconButtonProps) {
  return (
    <button
      id={id}
      type="button"
      aria-label={label}
      title={label}
      disabled={disabled}
      aria-disabled={atEnd}
      onClick={() => !atEnd && onClick()}
      className="flex size-11 items-center justify-center rounded-md text-muted -outline-offset-3 hover:bg-raised hover:text-text disabled:bg-transparent disabled:text-control-edge aria-disabled:bg-transparent aria-disabled:text-control-edge"
    >
      {children}
    </button>
  );
}

type LineProps = {
  transition: Transition;
  names: string; // of both songs, for screen readers
  canChoose: boolean;
  preview: PreviewState | null;
  onChoose: (number: number | null) => void;
  onTogglePreview: (preview: Preview) => void;
};

function TransitionLine(props: LineProps) {
  const { transition, names, canChoose, preview, onChoose, onTogglePreview } = props;
  const { mix_id, status, error, problems, options, picked } = transition;
  const chosen = chosenOption(transition);
  const current = preview !== null && preview.mixId === mix_id ? preview : null;
  return (
    <div className="border-t border-rule bg-paper-2 py-2.5 pr-4 pl-14 sm:pr-5 sm:pl-15">
      <div className="flex min-h-11 flex-wrap items-center gap-x-4 gap-y-2">
        <span className="flex min-w-0 flex-1 basis-56 flex-wrap items-center gap-x-3 gap-y-1">
          {status === 'missing' && <span className="text-muted">No transition yet</span>}
          {status !== 'ready' && <TrackStatus status={status} />}
          {status === 'ready' && !chosen && <span className="font-semibold">Ready</span>}
          {chosen && (
            <>
              <span className="font-semibold">{chosen.name}</span>
              <span className="text-muted">
                <Numbers text={lengthText(chosen.length_bars)} />
              </span>
              <FitBadge fit={fitWord(chosen.score, problems.length > 0)} />
            </>
          )}
        </span>
        {status === 'ready' && (
          <span className="flex w-full flex-wrap items-center gap-2 md:w-auto">
            {options.length > 0 && canChoose && (
              <span className="relative w-full min-w-0 sm:w-auto sm:flex-1 md:w-56 md:flex-none">
                <select
                  aria-label={`Transition from ${names}`}
                  value={picked && chosen ? chosen.number : ''}
                  onChange={(event) => onChoose(Number(event.target.value) || null)}
                  className={`${INPUT} appearance-none truncate pr-10`}
                >
                  <option value="">Automatic</option>
                  {options.map((option) => (
                    <option key={option.number} value={option.number} disabled={!option.fits}>
                      {optionLabel(option, options)}
                    </option>
                  ))}
                </select>
                <ChevronDownIcon className="pointer-events-none absolute top-3 right-3 size-5 text-muted" />
              </span>
            )}
            {chosen && (
              <PlanButton
                label={`${chosen.name}, ${names}`}
                playing={current?.playing ?? false}
                loading={current?.loading ?? false}
                disabled={current?.unplayable ?? false}
                onClick={() => onTogglePreview({ mixId: mix_id!, number: chosen.number })}
              />
            )}
            <Link
              href={`/studio/${mix_id}`}
              prefetch={false}
              aria-label={`FLX4 steps, ${names}`}
              className={buttonStyle('secondary')}
            >
              FLX4 steps
            </Link>
          </span>
        )}
      </div>
      {status === 'failed' && error && (
        <p className="mt-1 break-words text-danger">{asSentence(error)}</p>
      )}
      {problems.length > 0 && (
        <p className="mt-2 flex items-start gap-2 text-warning">
          <AlertIcon />
          <span>
            <Numbers text={`These songs are hard to mix: ${problems.join(', ')}.`} />
          </span>
        </p>
      )}
      {current?.error && (
        <div className="mt-2">
          <ErrorNote message={current.error.message} />
        </div>
      )}
      {current?.unplayable && (
        <div className="mt-2">
          <ErrorNote message="This browser can't play this mix." />
        </div>
      )}
    </div>
  );
}
