import { ApiException, TokenPair } from './types';

const STORAGE_KEY = 'auth_tokens';

export const tokenStore = {
  get(): TokenPair | null {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as TokenPair) : null;
  },
  set(tokens: TokenPair | null) {
    if (tokens) localStorage.setItem(STORAGE_KEY, JSON.stringify(tokens));
    else localStorage.removeItem(STORAGE_KEY);
  },
};

interface RequestOptions {
  method?: string;
  body?: unknown;
  auth?: boolean; // attach access token
  _retried?: boolean;
}

async function refreshAccessToken(): Promise<boolean> {
  const tokens = tokenStore.get();
  if (!tokens) return false;
  const res = await fetch('/api/auth/refresh', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh_token: tokens.refresh_token }),
  });
  if (!res.ok) {
    tokenStore.set(null);
    return false;
  }
  tokenStore.set((await res.json()) as TokenPair);
  return true;
}

export async function apiFetch<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const tokens = tokenStore.get();
  if ((opts.auth || tokens) && tokens) headers.Authorization = `Bearer ${tokens.access_token}`;

  const res = await fetch(path, {
    method: opts.method ?? 'GET',
    headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });

  if (res.status === 401 && !opts._retried && tokenStore.get()) {
    const refreshed = await refreshAccessToken();
    if (refreshed) return apiFetch<T>(path, { ...opts, _retried: true });
  }

  if (res.status === 204) return undefined as T;

  if (!res.ok) {
    let code = 'error';
    let message = res.statusText;
    try {
      const data = await res.json();
      code = data.error ?? code;
      message = data.message ?? message;
    } catch {
      /* non-JSON error body */
    }
    const retryAfterHeader = res.headers.get('Retry-After');
    throw new ApiException(res.status, code, message, retryAfterHeader ? Number(retryAfterHeader) : undefined);
  }

  return (await res.json()) as T;
}
