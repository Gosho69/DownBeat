export const INPUT =
  'h-11 w-full rounded-md border border-input-edge bg-paper-2 px-3 text-title text-text ' +
  'placeholder:text-muted hover:border-muted';

type Props = React.ComponentProps<'input'> & { label: string; hint?: string; id: string };

export function Field({ label, hint, id, ...props }: Props) {
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="font-semibold">
        {label}
      </label>
      <input
        id={id}
        className={INPUT}
        aria-describedby={hint ? `${id}-hint` : undefined}
        {...props}
      />
      {hint && (
        <p id={`${id}-hint`} className="text-label text-muted">
          {hint}
        </p>
      )}
    </div>
  );
}
