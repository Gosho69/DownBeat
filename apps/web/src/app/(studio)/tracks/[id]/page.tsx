import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { TrackPage } from '@/components/track-page';

export const metadata: Metadata = { title: 'Song' };

export default async function Page({ params }: PageProps<'/tracks/[id]'>) {
  const { id } = await params;
  if (!/^\d{1,9}$/.test(id)) notFound();
  return <TrackPage key={id} id={Number(id)} />;
}
