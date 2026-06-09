import { describe, expect, it } from 'vitest';
import { renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ReactNode } from 'react';
import { tokenStore } from '../api/client';
import { useDeactivateLink, useDeleteLink } from './useLinkMutations';

function wrapper({ children }: { children: ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe('link mutations', () => {
  it('deactivate hits the deactivate endpoint and returns the link', async () => {
    tokenStore.set({ access_token: 'a', refresh_token: 'r', token_type: 'bearer' });
    // seed a link via shorten
    await fetch('/api/shorten', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: 'https://x.example' }),
    });
    const { result } = renderHook(() => useDeactivateLink(), { wrapper });
    result.current.mutate(1);
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.status).toBe('deactivated');
  });

  it('delete returns 204 (void) without throwing', async () => {
    tokenStore.set({ access_token: 'a', refresh_token: 'r', token_type: 'bearer' });
    await fetch('/api/shorten', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: 'https://y.example' }),
    });
    const { result } = renderHook(() => useDeleteLink(), { wrapper });
    result.current.mutate(1);
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
  });
});
