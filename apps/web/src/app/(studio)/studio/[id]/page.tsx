import type { Metadata } from 'next';
import { MixPage } from '@/components/mix-page';

// No title from here: MixPage writes the names of the songs, and only one of the two would win.
export const metadata: Metadata = { title: { absolute: '' } };

export default async function Page({ params }: PageProps<'/studio/[id]'>) {
  const { id } = await params;
  return <MixPage key={id} id={Number(id)} />;
}
