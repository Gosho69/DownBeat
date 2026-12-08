import { ApiStatus } from '@/components/api-status';

export default function Home() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-3 p-8">
      <h1 className="flex items-center gap-3 font-display text-5xl font-extrabold">
        <span aria-hidden="true" className="size-6 rounded-md bg-tertiary" />
        DownBeat
      </h1>
      <ApiStatus />
    </main>
  );
}
