import type { Metadata } from 'next';
import { SetPage } from '@/components/set-page';

// No title from here: SetPage writes the name of the set, and only one of the two would win.
export const metadata: Metadata = { title: { absolute: '' } };

export default async function Page({ params }: PageProps<'/sets/[id]'>) {
  const { id } = await params;
  return <SetPage key={id} id={Number(id)} />;
}
