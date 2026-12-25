import { AlertIcon } from './icons';
import { Button } from './button';

/** An error in plain words, with a way to try again when that can help. */
export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-4 gap-y-3 text-danger">
      <span className="flex items-start gap-2 font-medium">
        <AlertIcon className="mt-px size-5" />
        {message}
      </span>
      {onRetry && <Button onClick={onRetry}>Try again</Button>}
    </div>
  );
}
