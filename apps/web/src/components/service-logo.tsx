import type { Service } from '@downbeat/shared';
import { SpotifyLogo, TidalLogo } from './icons';

/** The logo has to be on every page that shows something from the service. Its name is next to it. */
export function ServiceLogo({ service }: { service: Service }) {
  const Logo = service === 'spotify' ? SpotifyLogo : TidalLogo;
  return (
    <span className="flex size-12 shrink-0 items-center justify-center rounded-lg bg-console text-white">
      <Logo />
    </span>
  );
}
