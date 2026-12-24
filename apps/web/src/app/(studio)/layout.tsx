import { Shell } from '@/components/shell';

/** The layout of every page that needs a login. */
export default function StudioLayout({ children }: { children: React.ReactNode }) {
  return <Shell>{children}</Shell>;
}
