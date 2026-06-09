import { describe, expect, it } from 'vitest';
import { http, HttpResponse } from 'msw';
import { server } from '../test/setup';
import { apiFetch, tokenStore } from './client';
import { ApiException } from './types';

describe('apiFetch', () => {
  it('parses JSON on success', async () => {
    const data = await apiFetch<{ id: number; email: string }>('/api/auth/register', {
      method: 'POST',
      body: { email: 'new@example.com', password: 'Sup3rStr0ng!' },
    });
    expect(data.email).toBe('new@example.com');
  });

  it('throws ApiException with code/message on error', async () => {
    await expect(
      apiFetch('/api/auth/login', { method: 'POST', body: { email: 'x@example.com', password: 'wrong' } }),
    ).rejects.toMatchObject({ status: 401, code: 'unauthorized' });
  });

  it('attaches Retry-After to 429 exceptions', async () => {
    server.use(
      http.post('/api/shorten', () =>
        HttpResponse.json({ error: 'rate_limited', message: 'slow down' }, { status: 429, headers: { 'Retry-After': '30' } }),
      ),
    );
    try {
      await apiFetch('/api/shorten', { method: 'POST', body: { url: 'https://x.example' } });
      throw new Error('should have thrown');
    } catch (e) {
      expect(e).toBeInstanceOf(ApiException);
      expect((e as ApiException).retryAfter).toBe(30);
    }
  });

  it('refreshes the access token once on 401 then retries', async () => {
    tokenStore.set({ access_token: 'stale', refresh_token: 'refresh-1', token_type: 'bearer' });
    let calls = 0;
    server.use(
      http.get('/api/links', ({ request }) => {
        const auth = request.headers.get('authorization');
        calls += 1;
        if (auth === 'Bearer stale') {
          return HttpResponse.json({ error: 'unauthorized', message: 'expired' }, { status: 401 });
        }
        return HttpResponse.json({ items: [], total: 0, page: 1, page_size: 20 });
      }),
    );
    const data = await apiFetch<{ total: number }>('/api/links', { auth: true });
    expect(data.total).toBe(0);
    expect(calls).toBe(2); // first 401, retry after refresh succeeds
    expect(tokenStore.get()?.access_token).toBe('access-2');
  });
});
