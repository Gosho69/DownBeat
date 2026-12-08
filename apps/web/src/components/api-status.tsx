'use client';

import { useEffect, useState } from 'react';
import type { HealthResponse } from '@downbeat/shared';

type Status = 'checking' | 'ok' | 'offline';

export function ApiStatus() {
  const [status, setStatus] = useState<Status>('checking');
  const [version, setVersion] = useState<string | null>(null);

  useEffect(() => {
    fetch('/api/health')
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const body = (await res.json()) as HealthResponse;
        setVersion(body.version);
        setStatus('ok');
      })
      .catch(() => setStatus('offline'));
  }, []);

  return (
    <p role="status" className="font-mono text-sm text-muted">
      API: {status}
      {version ? ` (v${version})` : ''}
    </p>
  );
}
