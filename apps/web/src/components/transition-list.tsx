import type { MixPlan } from '@downbeat/shared';
import { fitWord } from '@/lib/blend';
import { lengthText } from '@/lib/sets';
import { Button } from './button';
import { PauseIcon, PlayIcon, SpinnerIcon } from './icons';
import { Numbers } from './numbers';

const FIT_STYLES = {
  Great: 'border-success/30 bg-success/15 text-success',
  Good: 'border-main/30 bg-main/15 text-light',
  Risky: 'border-warning/30 bg-warning/15 text-warning',
};

type Props = {
  plans: MixPlan[];
  selected: number;
  playing: boolean;
  loading: boolean; // the selected one was asked to play, but its sound isn't there yet
  unplayable: boolean; // this browser can't play the selected one
  hasProblems: boolean; // the songs are a poor match
  onSelect: (index: number) => void;
  onToggle: (index: number) => void;
};

/** The plans, the best first. A row shows its plan above, and its button also plays it. */
export function TransitionList({
  plans,
  selected,
  playing,
  loading,
  unplayable,
  hasProblems,
  onSelect,
  onToggle,
}: Props) {
  return (
    <section className="overflow-hidden rounded-lg border border-card-edge bg-paper shadow-card">
      <h2 className="flex h-14 items-center gap-2.5 border-b border-rule px-5 text-title font-semibold">
        Suggested transitions
        {/* The rules (b0) are not AI, a trained model is. */}
        {plans.some((plan) => plan.scored_by !== 'b0') && <AiTag />}
      </h2>
      <ol className="space-y-1 p-2">
        {plans.map((plan, i) => {
          const isSelected = i === selected;
          return (
            <li
              key={i}
              className={`flex items-center rounded-md pr-2 ${
                isSelected
                  ? 'bg-tint outline-[1.5px] -outline-offset-[1.5px] outline-main-strong'
                  : 'hover:bg-raised'
              }`}
            >
              <button
                type="button"
                aria-current={isSelected}
                onClick={() => onSelect(i)}
                className="grid min-h-15 min-w-0 flex-1 grid-cols-[1.75rem_minmax(0,1fr)] items-center gap-x-3 gap-y-1 rounded-md px-3 py-2 text-left sm:grid-cols-[1.75rem_minmax(0,1fr)_auto]"
              >
                <span
                  className={`flex size-7 items-center justify-center rounded-sm font-mono ${
                    isSelected ? 'bg-main-strong text-on-strong' : 'bg-canvas text-muted'
                  }`}
                >
                  {i + 1}
                </span>
                <span>
                  <span className="block text-title font-semibold">{plan.name}</span>
                  {/* Two plans can have the same name. These are the bars that land together. */}
                  <span className="block text-muted">
                    <Numbers
                      text={`Bar ${plan.exit_bar + 1} of A, bar ${plan.entry_bar + 1} of B`}
                    />
                  </span>
                </span>
                <span className="col-start-2 flex items-center gap-3 sm:col-start-3">
                  <span className="text-muted sm:w-20">
                    <Numbers text={lengthText(plan.length_bars)} />
                  </span>
                  <span className="sm:w-18">
                    <FitBadge fit={fitWord(plan.score, hasProblems)} />
                  </span>
                </span>
              </button>
              <PlanButton
                label={`${i + 1}, ${plan.name}`}
                playing={isSelected && playing}
                loading={isSelected && loading}
                disabled={isSelected && unplayable}
                onClick={() => onToggle(i)}
              />
            </li>
          );
        })}
      </ol>
    </section>
  );
}

export function FitBadge({ fit }: { fit: keyof typeof FIT_STYLES }) {
  return (
    <span
      className={`inline-block rounded-sm border px-2.5 py-0.5 text-label font-semibold ${FIT_STYLES[fit]}`}
    >
      {fit}
    </span>
  );
}

export function AiTag() {
  return (
    <span className="rounded-sm bg-accent-fill px-2 py-0.5 text-label font-semibold text-on-strong">
      AI
    </span>
  );
}

type PlanButtonProps = {
  label: string;
  playing: boolean;
  loading: boolean;
  disabled: boolean;
  onClick: () => void;
};

export function PlanButton({ label, playing, loading, disabled, onClick }: PlanButtonProps) {
  const word = loading ? 'Loading' : playing ? 'Pause' : 'Play';
  const PlanIcon = loading ? SpinnerIcon : playing ? PauseIcon : PlayIcon;
  return (
    <Button
      aria-label={`${word} ${label}`}
      disabled={disabled}
      onClick={onClick}
      className="px-3 sm:w-28"
    >
      <PlanIcon className="size-5" />
      <span className="hidden sm:inline">{word}</span>
    </Button>
  );
}
