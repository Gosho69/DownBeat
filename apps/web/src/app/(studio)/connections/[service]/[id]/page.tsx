import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { PlaylistPage } from '@/components/playlist-page';
import { isService } from '@/lib/playlists';

// No title from here: PlaylistPage writes the name of the playlist, and only one would win.
export const metadata: Metadata = { title: { absolute: '' } };

export default async function Page({ params }: PageProps<'/connections/[service]/[id]'>) {
  const { service, id } = await params;
  if (!isService(service)) notFound();
  return <PlaylistPage key={id} service={service} id={id} />;
}
