import { ApiStatus } from '@/components/api-status';

export default function Home() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-3 p-8">
      <h1 className="flex items-center gap-3 font-display text-5xl font-extrabold">
        <svg aria-hidden="true" width="32" height="32" viewBox="0 0 28 28">
          <rect x="2" y="2" width="6" height="24" className="fill-main-strong" />
          <rect x="10" y="17" width="4" height="9" className="fill-text" />
          <rect x="16" y="17" width="4" height="9" className="fill-text" />
          <rect x="22" y="17" width="4" height="9" className="fill-text" />
        </svg>
        downbeat
      </h1>
      <ApiStatus />
    </main>
  );
}
