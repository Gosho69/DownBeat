import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { TrackPage } from '@/components/track-page';

// No title from here: TrackPage writes the name of the song, and only one of the two would win.
export const metadata: Metadata = { title: { absolute: '' } };

export default async function Page({ params }: PageProps<'/tracks/[id]'>) {
  const { id } = await params;
  if (!/^\d{1,9}$/.test(id)) notFound();
  return <TrackPage key={id} id={Number(id)} />;
}
