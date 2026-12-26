import type { Service } from '@downbeat/shared';
import { SERVICES } from '@/lib/playlists';
import { ExternalLinkIcon } from './icons';

type Props = { service: Service; url: string | null; name: string };

/** Opens a song or playlist on its service, in a new tab. */
export function ServiceLink({ service, url, name }: Props) {
  if (!url) return null; // a file that the user added to the service has no page there
  const text = `Open ${SERVICES[service]}`;
  return (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      aria-label={`${text}: ${name}`} // for screen readers, which can list all links of a page
      className="flex h-11 shrink-0 items-center gap-2 rounded-md px-3 font-medium whitespace-nowrap text-muted -outline-offset-3 hover:text-text"
    >
      {text}
      <ExternalLinkIcon className="size-4" />
    </a>
  );
}
