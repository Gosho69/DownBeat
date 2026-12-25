import type { Metadata } from 'next';
import { MixPage } from '@/components/mix-page';

// No title from here: MixPage writes the names of the songs, and only one of the two would win.
export const metadata: Metadata = { title: { absolute: '' } };

export default async function Page({ params, searchParams }: PageProps<'/studio/[id]'>) {
  const { id } = await params;
  const { plan } = await searchParams; // a set links to the transition that it uses, from 1
  return <MixPage key={id} id={Number(id)} plan={Number(plan)} />;
}
