import type { Section } from '@downbeat/shared';
import { formatTime, sectionName } from '@/lib/format';

type Props = { sections: Section[]; time: number; onJump: (seconds: number) => void };

export function SectionList({ sections, time, onJump }: Props) {
  const current = sections.findLast((s) => s.start_s <= time + 0.01);
  return (
    <section className="overflow-hidden rounded-lg border border-card-edge bg-paper shadow-card">
      <h2 className="flex h-14 items-center border-b border-rule px-5 text-title font-semibold">
        Sections
      </h2>
      <ol>
        {sections.map((section) => (
          <li key={section.start_s} className="border-b border-rule last:border-0">
            <button
              type="button"
              onClick={() => onJump(section.start_s)}
              aria-current={section === current}
              className="grid h-13 w-full grid-cols-[4rem_1fr_auto] items-center px-5 text-left -outline-offset-3 hover:bg-raised aria-current:bg-tint"
            >
              <span className="font-mono text-data tabular-nums">
                {formatTime(section.start_s)}
              </span>
              <span className="text-title font-semibold">{sectionName(section.label)}</span>
              <span className="text-muted">
                <span className="font-mono text-data">{section.n_bars}</span>{' '}
                {section.n_bars === 1 ? 'bar' : 'bars'}
              </span>
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}
