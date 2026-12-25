/** "Bar of four": four beats, the first one tall. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 28 28" className={className}>
      <rect x="2" y="2" width="6" height="24" className="fill-main" />
      <rect x="10" y="17" width="4" height="9" className="fill-text" />
      <rect x="16" y="17" width="4" height="9" className="fill-text" />
      <rect x="22" y="17" width="4" height="9" className="fill-text" />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="flex items-center gap-2 font-display text-[20px] leading-none font-extrabold tracking-[-0.02em]">
      <LogoMark className="size-6" />
      downbeat
    </span>
  );
}
