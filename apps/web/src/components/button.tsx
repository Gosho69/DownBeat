const BASE =
  'inline-flex h-11 items-center justify-center gap-2 rounded-md border px-4 text-title font-semibold ' +
  'whitespace-nowrap transition-colors duration-[120ms] ' +
  'disabled:border-rule disabled:bg-rule disabled:text-muted disabled:shadow-none';

const STYLES = {
  primary:
    'border-main-strong-pressed bg-main-strong text-on-strong hover:bg-main-strong-hover ' +
    'active:bg-main-strong-pressed shadow-[inset_0_1px_0_rgb(255_255_255/0.3)] ' +
    'active:shadow-[inset_0_2px_3px_rgb(0_0_0/0.25)]',
  secondary:
    'border-control-edge border-b-control-shade bg-raised text-text hover:bg-raised-hover ' +
    'active:bg-paper active:shadow-[inset_0_2px_3px_rgb(0_0_0/0.35)]',
};

/** Also for links that look like a button. */
export function buttonStyle(kind: keyof typeof STYLES): string {
  return `${BASE} ${STYLES[kind]}`;
}

type Props = React.ComponentProps<'button'> & { kind?: keyof typeof STYLES };

export function Button({ kind = 'secondary', className = '', ...props }: Props) {
  return <button type="button" className={`${buttonStyle(kind)} ${className}`} {...props} />;
}
