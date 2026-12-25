'use client';

import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import type { Analysis, Mix, MixPlan, Track } from '@downbeat/shared';
import { barIndex, clipBars, clipTiming, planFacts } from '@/lib/blend';
import { formatTime } from '@/lib/format';
import { bandsQuery, mixSoundQuery, soundQuery } from '@/lib/queries';
import { bandsFromBars, type Bands } from '@/lib/waveform';
import { BlendView } from './blend-view';
import { Button } from './button';
import { ErrorNote } from './error-note';
import { PauseIcon, PlayIcon, SpinnerIcon } from './icons';
import { Numbers } from './numbers';
import { TransitionList } from './transition-list';
import { usePlayer } from './use-player';

type Props = {
  mix: Mix;
  plans: MixPlan[];
  first: number; // the plan to open. If there is no such plan, the best one opens.
  a: Analysis;
  b: Analysis;
};

/** A finished mix: the console with both songs, the list of transitions, and how to do them. */
export function MixStudio({ mix, plans, first, a, b }: Props) {
  const [selected, setSelected] = useState(plans[first] ? first : 0);
  const plan = plans[selected];
  const clip = useMemo(() => clipTiming(plan, a, b), [plan, a, b]);
  const bars = useMemo(() => clipBars(plan, a, clip), [plan, a, clip]);
  const sound = useQuery(mixSoundQuery(mix.id, selected + 1));
  const player = usePlayer(sound.data, sound.isError);
  const bandsA = useSongBands(mix.a.id, a);
  const bandsB = useSongBands(mix.b.id, b);

  function select(index: number) {
    if (index === selected) return;
    player.stop();
    setSelected(index);
  }

  function toggle() {
    if (player.playing || player.waiting) return player.pause();
    if (sound.isError) sound.refetch();
    player.play();
  }

  function togglePlan(index: number) {
    if (index === selected) return toggle();
    select(index);
    player.play();
  }

  return (
    <>
      <section
        aria-label="Player"
        className="rounded-xl border border-console-rule bg-console p-4 sm:p-6"
      >
        <audio {...player.audioProps} />
        <div className="mb-5 grid grid-cols-2 gap-4 sm:gap-12">
          <DeckInfo letter="A" track={mix.a} />
          <DeckInfo letter="B" track={mix.b} />
        </div>
        <BlendView
          plan={plan}
          clip={clip}
          bars={bars}
          a={a}
          b={b}
          bandsA={bandsA}
          bandsB={bandsB}
          time={player.time}
          onSeek={player.seek}
          onToggle={toggle}
        />
        <div className="mt-5 flex flex-wrap items-center gap-x-6 gap-y-4">
          <Button
            kind="primary"
            className="size-14! px-0"
            aria-label={player.waiting ? 'Loading' : player.playing ? 'Pause' : 'Play'}
            disabled={player.unplayable}
            onClick={toggle}
          >
            {player.waiting ? <SpinnerIcon /> : player.playing ? <PauseIcon /> : <PlayIcon />}
          </Button>
          <p className="font-mono text-readout tabular-nums">
            {formatTime(player.time)}
            <span className="text-data text-console-muted"> / {formatTime(clip.duration)}</span>
          </p>
          <p className="text-title text-console-muted">
            Bar{' '}
            <span className="font-mono text-text tabular-nums">
              {bars[barIndex(bars, player.time)].number}
            </span>
          </p>
          <dl className="grid w-full grid-cols-2 gap-3 xl:w-auto xl:flex-1 xl:auto-cols-fr xl:grid-flow-col xl:grid-cols-none">
            {planFacts(plan, clip, a, b).map(({ label, value }) => (
              <div
                key={label}
                className="rounded-md border border-console-rule bg-console-2 px-4 py-2.5"
              >
                <dt className="text-label text-console-muted">{label}</dt>
                <dd className="text-title font-semibold">
                  <Numbers text={value} />
                </dd>
              </div>
            ))}
          </dl>
        </div>
        {sound.isError && (
          <div className="mt-4">
            <ErrorNote message={sound.error.message} onRetry={() => sound.refetch()} />
          </div>
        )}
        {player.unplayable && (
          <div className="mt-4">
            <ErrorNote message="This browser can't play this mix." />
          </div>
        )}
      </section>
      <div className="mt-6">
        <TransitionList
          plans={plans}
          selected={selected}
          playing={player.playing}
          loading={player.waiting}
          unplayable={player.unplayable}
          hasProblems={mix.problems !== null && mix.problems.length > 0}
          onSelect={select}
          onToggle={togglePlan}
        />
      </div>
      <PlanDetails plan={plan} />
    </>
  );
}

/** The waveform of a whole song: from the levels per bar until its sound has been measured. */
function useSongBands(trackId: number, analysis: Analysis): Bands {
  const sound = useQuery(soundQuery(trackId));
  const { data: measured } = useQuery(bandsQuery(trackId, sound.data));
  const coarse = useMemo(
    () => bandsFromBars(analysis.bars, analysis.bar_levels, analysis.duration_s, 2400),
    [analysis],
  );
  return measured ?? coarse;
}

/** A song on its side of the console: A on the left, B mirrored on the right. */
function DeckInfo({ letter, track }: { letter: 'A' | 'B'; track: Track }) {
  const isB = letter === 'B';
  return (
    <div
      className={`flex flex-col gap-3 sm:items-center ${
        isB ? 'items-end text-right sm:flex-row-reverse' : 'sm:flex-row'
      }`}
    >
      <span
        className={`flex size-11 shrink-0 items-center justify-center rounded-md font-display text-[22px] font-black text-console ${
          isB ? 'bg-accent' : 'bg-main'
        }`}
      >
        {letter}
      </span>
      <div
        className={`flex min-w-0 flex-1 flex-col gap-1 xl:items-center xl:justify-between xl:gap-4 ${
          isB ? 'items-end xl:flex-row-reverse' : 'xl:flex-row'
        }`}
      >
        <p className="line-clamp-3 min-w-0 text-title font-semibold wrap-anywhere">{track.title}</p>
        <p className="flex shrink-0 gap-x-2 font-mono text-data sm:gap-x-4">
          <span className="whitespace-nowrap">
            {track.bpm?.toFixed(1)}{' '}
            <span className="font-sans text-label text-console-muted">BPM</span>
          </span>
          <span>
            <span className="sr-only">Key </span>
            {track.key_camelot}
          </span>
        </p>
      </div>
    </div>
  );
}

function PlanDetails({ plan }: { plan: MixPlan }) {
  const card = 'overflow-hidden rounded-lg border border-card-edge bg-paper shadow-card';
  const title =
    'flex min-h-14 items-center justify-between gap-4 border-b border-rule px-5 text-title font-semibold';
  return (
    <div className="mt-6 grid items-start gap-6 lg:grid-cols-2">
      <section className={card}>
        <h2 className={title}>Why this mix</h2>
        <ul className="space-y-3 p-5">
          {plan.reasons.map((reason) => (
            <li key={reason.term}>
              <Numbers text={reason.text} />
            </li>
          ))}
        </ul>
      </section>
      <section className={card}>
        <h2 className={title}>
          On the DDJ-FLX4
          <span className="font-normal text-muted">{plan.difficulty}</span>
        </h2>
        <ol className="space-y-3 p-5">
          {plan.tutorial.map((step, i) => (
            <li key={i} className="flex gap-3">
              <span className="w-6 shrink-0 text-right font-mono text-muted">{i + 1}</span>
              <span className="min-w-0">
                <Numbers text={step} />
              </span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
