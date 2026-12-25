import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query';
import { ApiError } from './api.ts';
import { endSession, isGuestError } from './queries.ts';

export function makeClient(): QueryClient {
  const onError = (error: Error) => {
    if (isGuestError(error)) endSession(client);
  };
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError }),
    mutationCache: new MutationCache({ onError }),
    defaultOptions: {
      queries: {
        // Without network, TanStack Query would wait and say nothing. We want the error on the
        // page, and a new try when the network is back.
        networkMode: 'always',
        refetchOnReconnect: true,
        staleTime: 30_000,
        // Once more if the server didn't answer. A clear "no" (4xx) won't change.
        retry: (failures, error) =>
          failures < 1 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
      },
      mutations: { networkMode: 'always' },
    },
  });
  return client;
}
