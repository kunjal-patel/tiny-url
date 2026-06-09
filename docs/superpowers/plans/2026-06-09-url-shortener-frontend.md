# URL Shortener — Frontend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a React + TypeScript SPA for the URL shortener: an anonymous shorten form on the landing page, register/login/logout, and a logged-in dashboard that lists, searches, paginates, creates (with optional custom alias), deactivates, and deletes the user's links.

**Architecture:** Vite + React + TypeScript single-page app. React Router for routing, TanStack Query for server state (fetch/cache/invalidate), a thin typed `apiClient` wrapping `fetch` that injects the JWT access token and transparently refreshes it on 401. Auth state lives in an `AuthContext` backed by `localStorage` (access + refresh tokens). The dev server proxies `/api` and bare `/{code}` to the backend on port 8085. Vitest + React Testing Library + MSW (Mock Service Worker) for tests — no live backend needed for the test suite.

**Tech Stack:** Node 20+, Vite 5, React 18, TypeScript 5, React Router 6, TanStack Query 5, Vitest, @testing-library/react, @testing-library/user-event, MSW 2.

**Backend contract (from the backend plan — must match exactly):**
- `POST /api/shorten` → `{ url, alias?, new_code? }` → `201 { id, code, short_url, destination, status, click_count, created_at }`. Errors: 400 invalid, 409 alias taken/reserved, 422 malicious, 429 `{ Retry-After }`. Auth optional (Bearer access token).
- `GET /{code}` → 302 redirect (browser-level; not called by the SPA's fetch layer).
- `POST /api/auth/register` → `{ email, password }` → `201 { id, email }`. 409 dup, 400/422 invalid.
- `POST /api/auth/login` → `{ email, password }` → `200 { access_token, refresh_token, token_type }`. 401, 429.
- `POST /api/auth/refresh` → `{ refresh_token }` → `200 { access_token, refresh_token, token_type }`. 401.
- `POST /api/auth/logout` → `{ refresh_token }` → `204`.
- `GET /api/links?q=&page=&page_size=` (Bearer) → `200 { items: LinkOut[], total, page, page_size }`. 401.
- `POST /api/links/{id}/deactivate` (Bearer) → `200 LinkOut`. 403, 404.
- `DELETE /api/links/{id}` (Bearer) → `204`. 403, 404.
- Error body shape: `{ "error": "<code>", "message": "<human text>" }`.

---

## Environment Notes (READ FIRST)

- Frontend lives in a **`frontend/`** subdirectory of `task3/` so it sits alongside the backend without colliding (`app/`, `migrations/` are backend).
- Backend runs on **http://localhost:8085** (see backend plan). The Vite dev proxy targets that.
- Use `npm` (assume Node 20+ available). If a specific Node version manager is in use, the engineer adapts; commands below use plain `npm`.
- All commands below are run from `task3/frontend/` unless stated otherwise.

---

## File Structure

```
task3/frontend/
├── package.json
├── tsconfig.json
├── tsconfig.node.json
├── vite.config.ts                 # dev proxy + vitest config
├── index.html
├── src/
│   ├── main.tsx                   # React root, Router, QueryClient providers
│   ├── App.tsx                    # routes + layout
│   ├── api/
│   │   ├── client.ts              # typed fetch wrapper + token injection + refresh-on-401
│   │   └── types.ts               # LinkOut, TokenPair, error types
│   ├── auth/
│   │   ├── AuthContext.tsx        # tokens in localStorage, login/logout/register helpers
│   │   └── RequireAuth.tsx        # route guard → redirect to /login
│   ├── hooks/
│   │   ├── useShorten.ts          # mutation: POST /api/shorten
│   │   ├── useLinks.ts            # query: GET /api/links (search/paginate)
│   │   └── useLinkMutations.ts    # deactivate + delete mutations w/ cache invalidation
│   ├── pages/
│   │   ├── HomePage.tsx           # anonymous shorten form + result
│   │   ├── LoginPage.tsx
│   │   ├── RegisterPage.tsx
│   │   └── DashboardPage.tsx      # list/search/paginate + create + row actions
│   ├── components/
│   │   ├── ShortenForm.tsx        # url + optional alias input, shared by Home & Dashboard
│   │   ├── LinkTable.tsx          # rows: short url, dest, created, clicks, status, actions
│   │   ├── SearchBar.tsx
│   │   ├── Pagination.tsx
│   │   └── NavBar.tsx             # links + login/logout state
│   └── test/
│       ├── setup.ts               # RTL + MSW server lifecycle
│       └── handlers.ts            # MSW request handlers (mock backend)
└── src/**/*.test.tsx              # colocated tests
```

---

## Story → Task Coverage Map (frontend slices)

| Story | Task(s) |
|---|---|
| Shorten a URL (anonymous) | 3 (ShortenForm), 4 (HomePage) |
| Custom alias | 3 (alias field + 409 handling) |
| Register an account | 5 |
| Log in / log out | 2 (auth + refresh), 6 (pages), 7 (NavBar) |
| User dashboard — list & search links | 8 (list/search/paginate) |
| Associate links with account & duplicate policy | 8 (dashboard shorten uses token), 9 (new_code toggle) |
| Deactivate / delete a link | 9 |
| Rate limiting (429 surfacing) | 3 (Retry-After message) |
| Malicious URL (422 surfacing) | 3 |
| URL validation (400 surfacing) | 3 |

(Redirect, caching, click counting, code generation, screening are backend-only; the FE only surfaces their results/errors.)

---

## Task 0: Scaffold the Vite + React + TS app

**Files:**
- Create: `frontend/` (via scaffold), then edit `package.json`, `vite.config.ts`, `tsconfig.json`

- [ ] **Step 1: Scaffold**

Run (from `task3/`):
```bash
npm create vite@latest frontend -- --template react-ts
cd frontend
npm install
```
Expected: `frontend/` with a working Vite React-TS template.

- [ ] **Step 2: Install runtime + dev deps**

Run (from `task3/frontend/`):
```bash
npm install react-router-dom @tanstack/react-query
npm install -D vitest @testing-library/react @testing-library/user-event @testing-library/jest-dom jsdom msw
```
Expected: installs without errors.

- [ ] **Step 3: Configure `vite.config.ts` (dev proxy + vitest)**

```typescript
/// <reference types="vitest" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': { target: 'http://localhost:8085', changeOrigin: true },
    },
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
});
```

- [ ] **Step 4: Add test script to `package.json`**

In the `"scripts"` block add:
```json
"test": "vitest run",
"test:watch": "vitest"
```

- [ ] **Step 5: Verify the dev build runs**

Run: `npm run build`
Expected: TypeScript compiles and Vite produces `dist/` with no errors.

- [ ] **Step 6: Commit**

```bash
cd /home/kunjal/Projects/POC/AI-tasks/task3
git add frontend
git commit -m "chore(fe): scaffold vite react-ts app + deps"
```

---

## Task 1: API types, MSW test harness

**Files:**
- Create: `src/api/types.ts`, `src/test/setup.ts`, `src/test/handlers.ts`

- [ ] **Step 1: Write `src/api/types.ts`**

```typescript
export type LinkStatus = 'active' | 'deactivated';

export interface LinkOut {
  id: number;
  code: string;
  short_url: string;
  destination: string;
  status: LinkStatus;
  click_count: number;
  created_at: string;
}

export interface LinkListOut {
  items: LinkOut[];
  total: number;
  page: number;
  page_size: number;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface ApiError {
  error: string;
  message: string;
}

export class ApiException extends Error {
  status: number;
  code: string;
  retryAfter?: number;
  constructor(status: number, code: string, message: string, retryAfter?: number) {
    super(message);
    this.status = status;
    this.code = code;
    this.retryAfter = retryAfter;
  }
}
```

- [ ] **Step 2: Write `src/test/handlers.ts` (MSW mock backend)**

```typescript
import { http, HttpResponse } from 'msw';

let links: any[] = [];
let nextId = 1;

export function resetMockState() {
  links = [];
  nextId = 1;
}

export const handlers = [
  http.post('/api/shorten', async ({ request }) => {
    const body = (await request.json()) as any;
    if (!body.url) {
      return HttpResponse.json({ error: 'invalid_url', message: 'URL is required.' }, { status: 400 });
    }
    if (body.url.includes('malware')) {
      return HttpResponse.json({ error: 'malicious_url', message: 'Unsafe destination.' }, { status: 422 });
    }
    if (body.alias === 'taken') {
      return HttpResponse.json({ error: 'alias_taken', message: 'Alias already taken.' }, { status: 409 });
    }
    const code = body.alias || `gen${nextId}`;
    const link = {
      id: nextId++, code, short_url: `http://localhost:8085/${code}`,
      destination: body.url.startsWith('http') ? body.url : `https://${body.url}`,
      status: 'active', click_count: 0, created_at: new Date(0).toISOString(),
    };
    links.push(link);
    return HttpResponse.json(link, { status: 201 });
  }),

  http.post('/api/auth/register', async ({ request }) => {
    const { email } = (await request.json()) as any;
    if (email === 'dup@example.com') {
      return HttpResponse.json({ error: 'conflict', message: 'Email exists.' }, { status: 409 });
    }
    return HttpResponse.json({ id: 1, email }, { status: 201 });
  }),

  http.post('/api/auth/login', async ({ request }) => {
    const { password } = (await request.json()) as any;
    if (password === 'wrong') {
      return HttpResponse.json({ error: 'unauthorized', message: 'Invalid email or password.' }, { status: 401 });
    }
    return HttpResponse.json(
      { access_token: 'access-1', refresh_token: 'refresh-1', token_type: 'bearer' },
      { status: 200 },
    );
  }),

  http.post('/api/auth/refresh', async () =>
    HttpResponse.json({ access_token: 'access-2', refresh_token: 'refresh-1', token_type: 'bearer' }, { status: 200 }),
  ),

  http.post('/api/auth/logout', () => new HttpResponse(null, { status: 204 })),

  http.get('/api/links', ({ request }) => {
    const url = new URL(request.url);
    const q = url.searchParams.get('q')?.toLowerCase();
    const page = Number(url.searchParams.get('page') ?? '1');
    const pageSize = Number(url.searchParams.get('page_size') ?? '20');
    let filtered = links;
    if (q) filtered = links.filter((l) => l.destination.toLowerCase().includes(q) || l.code.toLowerCase().includes(q));
    const start = (page - 1) * pageSize;
    return HttpResponse.json({
      items: filtered.slice(start, start + pageSize), total: filtered.length, page, page_size: pageSize,
    });
  }),

  http.post('/api/links/:id/deactivate', ({ params }) => {
    const link = links.find((l) => l.id === Number(params.id));
    if (!link) return HttpResponse.json({ error: 'not_found', message: 'Not found.' }, { status: 404 });
    link.status = 'deactivated';
    return HttpResponse.json(link, { status: 200 });
  }),

  http.delete('/api/links/:id', ({ params }) => {
    links = links.filter((l) => l.id !== Number(params.id));
    return new HttpResponse(null, { status: 204 });
  }),
];
```

- [ ] **Step 3: Write `src/test/setup.ts`**

```typescript
import '@testing-library/jest-dom';
import { afterAll, afterEach, beforeAll } from 'vitest';
import { setupServer } from 'msw/node';
import { handlers, resetMockState } from './handlers';

export const server = setupServer(...handlers);

beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
afterEach(() => {
  server.resetHandlers();
  resetMockState();
  localStorage.clear();
});
afterAll(() => server.close());
```

- [ ] **Step 4: Sanity test that MSW + vitest run**

Create `src/test/smoke.test.ts`:
```typescript
import { expect, it } from 'vitest';

it('runs the test harness', async () => {
  const res = await fetch('/api/shorten', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url: 'https://example.com' }),
  });
  expect(res.status).toBe(201);
});
```
Run: `npm test`
Expected: PASS (1 test). Then delete `src/test/smoke.test.ts`.

- [ ] **Step 5: Commit**

```bash
cd /home/kunjal/Projects/POC/AI-tasks/task3
git add frontend/src/api/types.ts frontend/src/test/
git commit -m "feat(fe): api types + MSW test harness"
```

---

## Task 2: API client with token injection + refresh-on-401

**Files:**
- Create: `src/api/client.ts`, `src/auth/AuthContext.tsx`
- Test: `src/api/client.test.ts`

- [ ] **Step 1: Write the failing test `src/api/client.test.ts`**

```typescript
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
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/api/client.test.ts`
Expected: FAIL — cannot find `./client`.

- [ ] **Step 3: Write `src/api/client.ts`**

```typescript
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
```

- [ ] **Step 4: Write `src/auth/AuthContext.tsx`**

```tsx
import { createContext, ReactNode, useContext, useMemo, useState } from 'react';
import { apiFetch, tokenStore } from '../api/client';
import { TokenPair } from '../api/types';

interface AuthState {
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [authed, setAuthed] = useState<boolean>(() => tokenStore.get() !== null);

  const value = useMemo<AuthState>(
    () => ({
      isAuthenticated: authed,
      async login(email, password) {
        const tokens = await apiFetch<TokenPair>('/api/auth/login', {
          method: 'POST',
          body: { email, password },
        });
        tokenStore.set(tokens);
        setAuthed(true);
      },
      async register(email, password) {
        await apiFetch('/api/auth/register', { method: 'POST', body: { email, password } });
      },
      async logout() {
        const tokens = tokenStore.get();
        if (tokens) {
          try {
            await apiFetch('/api/auth/logout', { method: 'POST', body: { refresh_token: tokens.refresh_token } });
          } catch {
            /* ignore — clear locally regardless */
          }
        }
        tokenStore.set(null);
        setAuthed(false);
      },
    }),
    [authed],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `npm test src/api/client.test.ts`
Expected: PASS (4 tests).

- [ ] **Step 6: Commit**

```bash
cd /home/kunjal/Projects/POC/AI-tasks/task3
git add frontend/src/api/client.ts frontend/src/api/client.test.ts frontend/src/auth/AuthContext.tsx
git commit -m "feat(fe): api client with token injection + refresh-on-401; auth context"
```

---

## Task 3: ShortenForm component (url + optional alias, error surfacing)

**Story:** Shorten a URL, Custom alias, error surfacing for 400/409/422/429. **Files:**
- Create: `src/hooks/useShorten.ts`, `src/components/ShortenForm.tsx`
- Test: `src/components/ShortenForm.test.tsx`

- [ ] **Step 1: Write `src/hooks/useShorten.ts`**

```typescript
import { useMutation } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { LinkOut } from '../api/types';

interface ShortenInput {
  url: string;
  alias?: string;
  new_code?: boolean;
}

export function useShorten() {
  return useMutation<LinkOut, Error, ShortenInput>({
    mutationFn: (input) => apiFetch<LinkOut>('/api/shorten', { method: 'POST', body: input, auth: true }),
  });
}
```

- [ ] **Step 2: Write the failing test `src/components/ShortenForm.test.tsx`**

```tsx
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ShortenForm } from './ShortenForm';

function renderForm() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ShortenForm />
    </QueryClientProvider>,
  );
}

describe('ShortenForm', () => {
  it('shows the short URL on success', async () => {
    renderForm();
    await userEvent.type(screen.getByLabelText(/long url/i), 'https://example.com/page');
    await userEvent.click(screen.getByRole('button', { name: /shorten/i }));
    expect(await screen.findByText(/localhost:8085\/gen1/)).toBeInTheDocument();
  });

  it('shows a safety message on a flagged URL (422)', async () => {
    renderForm();
    await userEvent.type(screen.getByLabelText(/long url/i), 'https://malware.test/x');
    await userEvent.click(screen.getByRole('button', { name: /shorten/i }));
    expect(await screen.findByText(/unsafe destination/i)).toBeInTheDocument();
  });

  it('shows a 409 message when alias is taken', async () => {
    renderForm();
    await userEvent.type(screen.getByLabelText(/long url/i), 'https://example.com');
    await userEvent.type(screen.getByLabelText(/custom alias/i), 'taken');
    await userEvent.click(screen.getByRole('button', { name: /shorten/i }));
    expect(await screen.findByText(/already taken/i)).toBeInTheDocument();
  });

  it('shows a 400 message on empty url submit attempt', async () => {
    renderForm();
    // type a space then clear to bypass the required attr, force server 400
    await userEvent.type(screen.getByLabelText(/long url/i), ' ');
    await userEvent.click(screen.getByRole('button', { name: /shorten/i }));
    expect(await screen.findByText(/url is required/i)).toBeInTheDocument();
  });
});
```

- [ ] **Step 3: Run to verify failure**

Run: `npm test src/components/ShortenForm.test.tsx`
Expected: FAIL — cannot find `./ShortenForm`.

- [ ] **Step 4: Write `src/components/ShortenForm.tsx`**

```tsx
import { FormEvent, useState } from 'react';
import { useShorten } from '../hooks/useShorten';
import { ApiException } from '../api/types';

export function ShortenForm({ onCreated }: { onCreated?: () => void }) {
  const [url, setUrl] = useState('');
  const [alias, setAlias] = useState('');
  const mutation = useShorten();

  function errorMessage(err: unknown): string {
    if (err instanceof ApiException) {
      if (err.status === 429) {
        return `Too many requests. Try again in ${err.retryAfter ?? 'a few'} seconds.`;
      }
      return err.message;
    }
    return 'Something went wrong.';
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    mutation.mutate(
      { url: url.trim(), alias: alias.trim() || undefined },
      { onSuccess: () => onCreated?.() },
    );
  }

  return (
    <form onSubmit={handleSubmit}>
      <label>
        Long URL
        <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/page" />
      </label>
      <label>
        Custom alias (optional)
        <input value={alias} onChange={(e) => setAlias(e.target.value)} placeholder="my-brand" />
      </label>
      <button type="submit" disabled={mutation.isPending}>
        {mutation.isPending ? 'Shortening…' : 'Shorten'}
      </button>

      {mutation.isError && <p role="alert">{errorMessage(mutation.error)}</p>}
      {mutation.isSuccess && (
        <p>
          Short URL:{' '}
          <a href={mutation.data.short_url}>{mutation.data.short_url}</a>
        </p>
      )}
    </form>
  );
}
```

> Note: `<input>` has no `required` attribute so the empty/space case reaches the server and exercises the 400 path (matching the test). Client-side `required` can be added later; the spec's source of truth for validation is the backend.

- [ ] **Step 5: Run the test to verify it passes**

Run: `npm test src/components/ShortenForm.test.tsx`
Expected: PASS (4 tests).

- [ ] **Step 6: Commit**

```bash
cd /home/kunjal/Projects/POC/AI-tasks/task3
git add frontend/src/hooks/useShorten.ts frontend/src/components/ShortenForm.tsx frontend/src/components/ShortenForm.test.tsx
git commit -m "feat(fe): ShortenForm with alias + 400/409/422/429 error surfacing"
```

---

## Task 4: HomePage (anonymous shorten landing)

**Story:** Shorten a URL (anonymous). **Files:**
- Create: `src/pages/HomePage.tsx`
- Test: `src/pages/HomePage.test.tsx`

- [ ] **Step 1: Write the failing test `src/pages/HomePage.test.tsx`**

```tsx
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { HomePage } from './HomePage';

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <HomePage />
    </QueryClientProvider>,
  );
}

describe('HomePage', () => {
  it('renders a heading and the shorten form', () => {
    renderPage();
    expect(screen.getByRole('heading', { name: /shorten/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/long url/i)).toBeInTheDocument();
  });

  it('shortens a url anonymously', async () => {
    renderPage();
    await userEvent.type(screen.getByLabelText(/long url/i), 'https://anon.example');
    await userEvent.click(screen.getByRole('button', { name: /shorten/i }));
    expect(await screen.findByText(/localhost:8085\/gen1/)).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/pages/HomePage.test.tsx`
Expected: FAIL — cannot find `./HomePage`.

- [ ] **Step 3: Write `src/pages/HomePage.tsx`**

```tsx
import { ShortenForm } from '../components/ShortenForm';

export function HomePage() {
  return (
    <main>
      <h1>Shorten a URL</h1>
      <p>Paste a long link and get a short one. No account needed.</p>
      <ShortenForm />
    </main>
  );
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `npm test src/pages/HomePage.test.tsx`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
cd /home/kunjal/Projects/POC/AI-tasks/task3
git add frontend/src/pages/HomePage.tsx frontend/src/pages/HomePage.test.tsx
git commit -m "feat(fe): anonymous shorten landing page"
```

---

## Task 5: RegisterPage

**Story:** Register an account. **Files:**
- Create: `src/pages/RegisterPage.tsx`
- Test: `src/pages/RegisterPage.test.tsx`

- [ ] **Step 1: Write the failing test `src/pages/RegisterPage.test.tsx`**

```tsx
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext';
import { RegisterPage } from './RegisterPage';

function renderPage() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <RegisterPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('RegisterPage', () => {
  it('shows a success message on valid registration', async () => {
    renderPage();
    await userEvent.type(screen.getByLabelText(/email/i), 'new@example.com');
    await userEvent.type(screen.getByLabelText(/password/i), 'Sup3rStr0ng!');
    await userEvent.click(screen.getByRole('button', { name: /create account/i }));
    expect(await screen.findByText(/account created/i)).toBeInTheDocument();
  });

  it('shows a 409 message for a duplicate email', async () => {
    renderPage();
    await userEvent.type(screen.getByLabelText(/email/i), 'dup@example.com');
    await userEvent.type(screen.getByLabelText(/password/i), 'Sup3rStr0ng!');
    await userEvent.click(screen.getByRole('button', { name: /create account/i }));
    expect(await screen.findByText(/email exists/i)).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/pages/RegisterPage.test.tsx`
Expected: FAIL — cannot find `./RegisterPage`.

- [ ] **Step 3: Write `src/pages/RegisterPage.tsx`**

```tsx
import { FormEvent, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';
import { ApiException } from '../api/types';

export function RegisterPage() {
  const { register } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await register(email, password);
      setDone(true);
    } catch (err) {
      setError(err instanceof ApiException ? err.message : 'Registration failed.');
    }
  }

  if (done) {
    return (
      <main>
        <h1>Account created</h1>
        <p>Your account is ready. <Link to="/login">Log in</Link>.</p>
      </main>
    );
  }

  return (
    <main>
      <h1>Create account</h1>
      <form onSubmit={handleSubmit}>
        <label>
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <button type="submit">Create account</button>
        {error && <p role="alert">{error}</p>}
      </form>
      <p>Already have an account? <Link to="/login">Log in</Link></p>
    </main>
  );
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `npm test src/pages/RegisterPage.test.tsx`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
cd /home/kunjal/Projects/POC/AI-tasks/task3
git add frontend/src/pages/RegisterPage.tsx frontend/src/pages/RegisterPage.test.tsx
git commit -m "feat(fe): register page"
```

---

## Task 6: LoginPage

**Story:** Log in / log out. **Files:**
- Create: `src/pages/LoginPage.tsx`
- Test: `src/pages/LoginPage.test.tsx`

- [ ] **Step 1: Write the failing test `src/pages/LoginPage.test.tsx`**

```tsx
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext';
import { LoginPage } from './LoginPage';

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/login']}>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/dashboard" element={<div>Dashboard Home</div>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('LoginPage', () => {
  it('navigates to dashboard on success', async () => {
    renderPage();
    await userEvent.type(screen.getByLabelText(/email/i), 'a@example.com');
    await userEvent.type(screen.getByLabelText(/password/i), 'Sup3rStr0ng!');
    await userEvent.click(screen.getByRole('button', { name: /log in/i }));
    expect(await screen.findByText(/dashboard home/i)).toBeInTheDocument();
  });

  it('shows a generic error on bad credentials', async () => {
    renderPage();
    await userEvent.type(screen.getByLabelText(/email/i), 'a@example.com');
    await userEvent.type(screen.getByLabelText(/password/i), 'wrong');
    await userEvent.click(screen.getByRole('button', { name: /log in/i }));
    expect(await screen.findByText(/invalid email or password/i)).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/pages/LoginPage.test.tsx`
Expected: FAIL — cannot find `./LoginPage`.

- [ ] **Step 3: Write `src/pages/LoginPage.tsx`**

```tsx
import { FormEvent, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';
import { ApiException } from '../api/types';

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await login(email, password);
      navigate('/dashboard');
    } catch (err) {
      if (err instanceof ApiException && err.status === 429) {
        setError(`Too many attempts. Try again in ${err.retryAfter ?? 'a few'} seconds.`);
      } else {
        setError(err instanceof ApiException ? err.message : 'Login failed.');
      }
    }
  }

  return (
    <main>
      <h1>Log in</h1>
      <form onSubmit={handleSubmit}>
        <label>
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <button type="submit">Log in</button>
        {error && <p role="alert">{error}</p>}
      </form>
      <p>No account? <Link to="/register">Register</Link></p>
    </main>
  );
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `npm test src/pages/LoginPage.test.tsx`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
cd /home/kunjal/Projects/POC/AI-tasks/task3
git add frontend/src/pages/LoginPage.tsx frontend/src/pages/LoginPage.test.tsx
git commit -m "feat(fe): login page with generic error + 429 surfacing"
```

---

## Task 7: NavBar, RequireAuth guard, App routing, root providers

**Story:** Log in / log out (navigation state). **Files:**
- Create: `src/components/NavBar.tsx`, `src/auth/RequireAuth.tsx`, `src/App.tsx`, `src/main.tsx` (replace template)
- Test: `src/components/NavBar.test.tsx`

- [ ] **Step 1: Write the failing test `src/components/NavBar.test.tsx`**

```tsx
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext';
import { tokenStore } from '../api/client';
import { NavBar } from './NavBar';

function renderNav() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <NavBar />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('NavBar', () => {
  it('shows login/register when logged out', () => {
    renderNav();
    expect(screen.getByRole('link', { name: /log in/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /log out/i })).not.toBeInTheDocument();
  });

  it('shows logout + dashboard when logged in', () => {
    tokenStore.set({ access_token: 'a', refresh_token: 'r', token_type: 'bearer' });
    renderNav();
    expect(screen.getByRole('link', { name: /dashboard/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /log out/i })).toBeInTheDocument();
  });

  it('logs out when the logout button is clicked', async () => {
    tokenStore.set({ access_token: 'a', refresh_token: 'r', token_type: 'bearer' });
    renderNav();
    await userEvent.click(screen.getByRole('button', { name: /log out/i }));
    expect(await screen.findByRole('link', { name: /log in/i })).toBeInTheDocument();
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npm test src/components/NavBar.test.tsx`
Expected: FAIL — cannot find `./NavBar`.

- [ ] **Step 3: Write `src/components/NavBar.tsx`**

```tsx
import { Link } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';

export function NavBar() {
  const { isAuthenticated, logout } = useAuth();
  return (
    <nav>
      <Link to="/">Home</Link>
      {isAuthenticated ? (
        <>
          <Link to="/dashboard">Dashboard</Link>
          <button type="button" onClick={() => logout()}>Log out</button>
        </>
      ) : (
        <>
          <Link to="/login">Log in</Link>
          <Link to="/register">Register</Link>
        </>
      )}
    </nav>
  );
}
```

- [ ] **Step 4: Write `src/auth/RequireAuth.tsx`**

```tsx
import { ReactNode } from 'react';
import { Navigate } from 'react-router-dom';
import { useAuth } from './AuthContext';

export function RequireAuth({ children }: { children: ReactNode }) {
  const { isAuthenticated } = useAuth();
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  return <>{children}</>;
}
```

- [ ] **Step 5: Write `src/App.tsx`**

```tsx
import { Route, Routes } from 'react-router-dom';
import { NavBar } from './components/NavBar';
import { HomePage } from './pages/HomePage';
import { LoginPage } from './pages/LoginPage';
import { RegisterPage } from './pages/RegisterPage';
import { DashboardPage } from './pages/DashboardPage';
import { RequireAuth } from './auth/RequireAuth';

export function App() {
  return (
    <>
      <NavBar />
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route
          path="/dashboard"
          element={
            <RequireAuth>
              <DashboardPage />
            </RequireAuth>
          }
        />
      </Routes>
    </>
  );
}
```

- [ ] **Step 6: Replace `src/main.tsx`**

```tsx
import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from './auth/AuthContext';
import { App } from './App';

const queryClient = new QueryClient();

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </QueryClientProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
```

> `DashboardPage` is created in Task 8. To keep `App.tsx` compiling now, create a one-line stub: `export function DashboardPage() { return <div>Dashboard</div>; }` in `src/pages/DashboardPage.tsx`, replaced fully in Task 8.

- [ ] **Step 7: Run the test to verify it passes**

Run: `npm test src/components/NavBar.test.tsx`
Expected: PASS (3 tests).

- [ ] **Step 8: Commit**

```bash
cd /home/kunjal/Projects/POC/AI-tasks/task3
git add frontend/src/components/NavBar.tsx frontend/src/components/NavBar.test.tsx frontend/src/auth/RequireAuth.tsx frontend/src/App.tsx frontend/src/main.tsx frontend/src/pages/DashboardPage.tsx
git commit -m "feat(fe): navbar, route guard, app routing, root providers"
```

---

## Task 8: Dashboard list, search, pagination

**Story:** User dashboard — list & search links. **Files:**
- Create: `src/hooks/useLinks.ts`, `src/components/SearchBar.tsx`, `src/components/Pagination.tsx`, `src/components/LinkTable.tsx`
- Modify: `src/pages/DashboardPage.tsx` (replace stub)
- Test: `src/pages/DashboardPage.test.tsx`

- [ ] **Step 1: Write `src/hooks/useLinks.ts`**

```typescript
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { LinkListOut } from '../api/types';

export function useLinks(query: string, page: number, pageSize = 10) {
  return useQuery<LinkListOut>({
    queryKey: ['links', query, page, pageSize],
    queryFn: () => {
      const params = new URLSearchParams();
      if (query) params.set('q', query);
      params.set('page', String(page));
      params.set('page_size', String(pageSize));
      return apiFetch<LinkListOut>(`/api/links?${params.toString()}`, { auth: true });
    },
  });
}
```

- [ ] **Step 2: Write `src/components/SearchBar.tsx`**

```tsx
export function SearchBar({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <input
      type="search"
      aria-label="Search links"
      placeholder="Search by destination or alias"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}
```

- [ ] **Step 3: Write `src/components/Pagination.tsx`**

```tsx
export function Pagination({
  page,
  total,
  pageSize,
  onPage,
}: {
  page: number;
  total: number;
  pageSize: number;
  onPage: (p: number) => void;
}) {
  const lastPage = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div>
      <button type="button" onClick={() => onPage(page - 1)} disabled={page <= 1}>
        Previous
      </button>
      <span>
        Page {page} of {lastPage}
      </span>
      <button type="button" onClick={() => onPage(page + 1)} disabled={page >= lastPage}>
        Next
      </button>
    </div>
  );
}
```

- [ ] **Step 4: Write `src/components/LinkTable.tsx`**

```tsx
import { LinkOut } from '../api/types';

interface Props {
  links: LinkOut[];
  onDeactivate: (id: number) => void;
  onDelete: (id: number) => void;
}

export function LinkTable({ links, onDeactivate, onDelete }: Props) {
  if (links.length === 0) return <p>No links yet.</p>;
  return (
    <table>
      <thead>
        <tr>
          <th>Short URL</th>
          <th>Destination</th>
          <th>Created</th>
          <th>Clicks</th>
          <th>Status</th>
          <th>Actions</th>
        </tr>
      </thead>
      <tbody>
        {links.map((l) => (
          <tr key={l.id}>
            <td><a href={l.short_url}>{l.short_url}</a></td>
            <td>{l.destination}</td>
            <td>{new Date(l.created_at).toLocaleDateString()}</td>
            <td>{l.click_count}</td>
            <td>{l.status}</td>
            <td>
              <button type="button" onClick={() => onDeactivate(l.id)} disabled={l.status === 'deactivated'}>
                Deactivate
              </button>
              <button type="button" onClick={() => onDelete(l.id)}>Delete</button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
```

- [ ] **Step 5: Write the failing test `src/pages/DashboardPage.test.tsx`**

```tsx
import { describe, expect, it, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from '../auth/AuthContext';
import { tokenStore } from '../api/client';
import { DashboardPage } from './DashboardPage';

function renderDash() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <DashboardPage />
        </AuthProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  tokenStore.set({ access_token: 'a', refresh_token: 'r', token_type: 'bearer' });
});

describe('DashboardPage', () => {
  it('shows a newly created link in the table', async () => {
    renderDash();
    await userEvent.type(screen.getByLabelText(/long url/i), 'https://mine.example/1');
    await userEvent.click(screen.getByRole('button', { name: /^shorten$/i }));
    expect(await screen.findByText('https://mine.example/1')).toBeInTheDocument();
  });

  it('filters the table by search term', async () => {
    renderDash();
    await userEvent.type(screen.getByLabelText(/long url/i), 'https://apple.example');
    await userEvent.click(screen.getByRole('button', { name: /^shorten$/i }));
    await screen.findByText('https://apple.example');
    await userEvent.type(screen.getByLabelText(/long url/i), 'https://banana.example');
    await userEvent.click(screen.getByRole('button', { name: /^shorten$/i }));
    await screen.findByText('https://banana.example');

    await userEvent.type(screen.getByLabelText(/search links/i), 'banana');
    expect(await screen.findByText('https://banana.example')).toBeInTheDocument();
    expect(screen.queryByText('https://apple.example')).not.toBeInTheDocument();
  });
});
```

- [ ] **Step 6: Run to verify failure**

Run: `npm test src/pages/DashboardPage.test.tsx`
Expected: FAIL — `DashboardPage` is still the stub (no form/table).

- [ ] **Step 7: Replace `src/pages/DashboardPage.tsx`**

```tsx
import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ShortenForm } from '../components/ShortenForm';
import { SearchBar } from '../components/SearchBar';
import { Pagination } from '../components/Pagination';
import { LinkTable } from '../components/LinkTable';
import { useLinks } from '../hooks/useLinks';
import { useDeactivateLink, useDeleteLink } from '../hooks/useLinkMutations';

const PAGE_SIZE = 10;

export function DashboardPage() {
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const queryClient = useQueryClient();
  const { data, isLoading } = useLinks(query, page, PAGE_SIZE);
  const deactivate = useDeactivateLink();
  const del = useDeleteLink();

  function refresh() {
    queryClient.invalidateQueries({ queryKey: ['links'] });
  }

  return (
    <main>
      <h1>My links</h1>
      <ShortenForm onCreated={refresh} />
      <SearchBar
        value={query}
        onChange={(v) => {
          setQuery(v);
          setPage(1);
        }}
      />
      {isLoading ? (
        <p>Loading…</p>
      ) : (
        <>
          <LinkTable
            links={data?.items ?? []}
            onDeactivate={(id) => deactivate.mutate(id)}
            onDelete={(id) => del.mutate(id)}
          />
          <Pagination page={page} total={data?.total ?? 0} pageSize={PAGE_SIZE} onPage={setPage} />
        </>
      )}
    </main>
  );
}
```

> `useDeactivateLink` / `useDeleteLink` come from Task 9. Create `src/hooks/useLinkMutations.ts` now (Task 9 Step 1 content) so this import resolves; its tests are in Task 9.

- [ ] **Step 8: Run the test to verify it passes**

Run: `npm test src/pages/DashboardPage.test.tsx`
Expected: PASS (2 tests).

- [ ] **Step 9: Commit**

```bash
cd /home/kunjal/Projects/POC/AI-tasks/task3
git add frontend/src/hooks/useLinks.ts frontend/src/components/SearchBar.tsx frontend/src/components/Pagination.tsx frontend/src/components/LinkTable.tsx frontend/src/pages/DashboardPage.tsx frontend/src/pages/DashboardPage.test.tsx
git commit -m "feat(fe): dashboard list, search, pagination + create"
```

---

## Task 9: Deactivate / delete from the dashboard (+ new_code toggle)

**Stories:** Deactivate / delete a link; Associate links — duplicate policy (`new_code`). **Files:**
- Create: `src/hooks/useLinkMutations.ts` (replace the Task 8 stub with full content if stubbed)
- Modify: `src/components/ShortenForm.tsx` (add optional "new code" toggle), `src/pages/DashboardPage.test.tsx` (append)
- Test: `src/hooks/useLinkMutations.test.tsx`

- [ ] **Step 1: Write `src/hooks/useLinkMutations.ts`**

```typescript
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { LinkOut } from '../api/types';

export function useDeactivateLink() {
  const qc = useQueryClient();
  return useMutation<LinkOut, Error, number>({
    mutationFn: (id) => apiFetch<LinkOut>(`/api/links/${id}/deactivate`, { method: 'POST', auth: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['links'] }),
  });
}

export function useDeleteLink() {
  const qc = useQueryClient();
  return useMutation<void, Error, number>({
    mutationFn: (id) => apiFetch<void>(`/api/links/${id}`, { method: 'DELETE', auth: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['links'] }),
  });
}
```

- [ ] **Step 2: Write the failing test `src/hooks/useLinkMutations.test.tsx`**

```tsx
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
```

- [ ] **Step 3: Run to verify failure**

Run: `npm test src/hooks/useLinkMutations.test.tsx`
Expected: FAIL if the hook file was only a stub; PASS-shaped once Step 1 content is in. If it fails on import, confirm Step 1 file content matches.

- [ ] **Step 4: Add the `new_code` toggle to `src/components/ShortenForm.tsx`**

Add a checkbox state and include it in the mutation payload. Replace the component body's state + form with:
```tsx
import { FormEvent, useState } from 'react';
import { useShorten } from '../hooks/useShorten';
import { ApiException } from '../api/types';

export function ShortenForm({ onCreated, showNewCode = false }: { onCreated?: () => void; showNewCode?: boolean }) {
  const [url, setUrl] = useState('');
  const [alias, setAlias] = useState('');
  const [newCode, setNewCode] = useState(false);
  const mutation = useShorten();

  function errorMessage(err: unknown): string {
    if (err instanceof ApiException) {
      if (err.status === 429) return `Too many requests. Try again in ${err.retryAfter ?? 'a few'} seconds.`;
      return err.message;
    }
    return 'Something went wrong.';
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    mutation.mutate(
      { url: url.trim(), alias: alias.trim() || undefined, new_code: newCode || undefined },
      { onSuccess: () => onCreated?.() },
    );
  }

  return (
    <form onSubmit={handleSubmit}>
      <label>
        Long URL
        <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/page" />
      </label>
      <label>
        Custom alias (optional)
        <input value={alias} onChange={(e) => setAlias(e.target.value)} placeholder="my-brand" />
      </label>
      {showNewCode && (
        <label>
          <input type="checkbox" checked={newCode} onChange={(e) => setNewCode(e.target.checked)} />
          Force a new code (skip de-duplication)
        </label>
      )}
      <button type="submit" disabled={mutation.isPending}>
        {mutation.isPending ? 'Shortening…' : 'Shorten'}
      </button>
      {mutation.isError && <p role="alert">{errorMessage(mutation.error)}</p>}
      {mutation.isSuccess && (
        <p>
          Short URL: <a href={mutation.data.short_url}>{mutation.data.short_url}</a>
        </p>
      )}
    </form>
  );
}
```
Then in `src/pages/DashboardPage.tsx`, pass `showNewCode`:
```tsx
<ShortenForm onCreated={refresh} showNewCode />
```

- [ ] **Step 5: Append a deactivate test to `src/pages/DashboardPage.test.tsx`**

```tsx
it('deactivates a link from the table', async () => {
  renderDash();
  await userEvent.type(screen.getByLabelText(/long url/i), 'https://kill.example');
  await userEvent.click(screen.getByRole('button', { name: /^shorten$/i }));
  await screen.findByText('https://kill.example');
  await userEvent.click(screen.getByRole('button', { name: /deactivate/i }));
  expect(await screen.findByText(/deactivated/i)).toBeInTheDocument();
});
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `npm test src/hooks/useLinkMutations.test.tsx src/pages/DashboardPage.test.tsx`
Expected: PASS (all). Earlier ShortenForm tests still pass (the `showNewCode` prop defaults to `false`, so the existing form markup is unchanged when omitted).

- [ ] **Step 7: Run the full FE suite**

Run: `npm test`
Expected: all FE tests PASS.

- [ ] **Step 8: Commit**

```bash
cd /home/kunjal/Projects/POC/AI-tasks/task3
git add frontend/src/hooks/useLinkMutations.ts frontend/src/hooks/useLinkMutations.test.tsx frontend/src/components/ShortenForm.tsx frontend/src/pages/DashboardPage.tsx frontend/src/pages/DashboardPage.test.tsx
git commit -m "feat(fe): deactivate/delete actions + new_code toggle"
```

---

## Task 10: End-to-end smoke against the live backend (manual)

**Files:** none (manual verification)

- [ ] **Step 1: Start the backend**

From `task3/`: `docker compose up --build -d` (per backend plan Task 18). Confirm `curl -s http://localhost:8085/health` → `{"status":"ok"}`.

- [ ] **Step 2: Start the FE dev server**

From `task3/frontend/`: `npm run dev`
Expected: Vite serves on its default port (5173) and proxies `/api` to 8085.

- [ ] **Step 3: Manual walkthrough**

Verify in the browser:
1. Home → paste `example.com/hello` → Shorten → short URL appears; clicking it 302-redirects (open in new tab).
2. Register a new account → "Account created".
3. Log in → lands on Dashboard.
4. Dashboard → shorten a URL → it appears in the table with click count 0.
5. Re-shorten the same URL → same code (dedup). Tick "Force a new code" → different code.
6. Search filters the table; pagination works with >10 links.
7. Deactivate a link → status flips to `deactivated`; visiting its short URL → 410.
8. Delete a link → row disappears; short URL → 404.
9. Log out → NavBar shows Log in / Register; `/dashboard` redirects to `/login`.

- [ ] **Step 4: Build for production**

Run: `npm run build`
Expected: clean TypeScript compile + `dist/` produced.

- [ ] **Step 5: Commit any fixes found during the walkthrough**

```bash
cd /home/kunjal/Projects/POC/AI-tasks/task3
git add -A
git commit -m "fix(fe): adjustments from e2e smoke walkthrough" || echo "nothing to commit"
```

---

## Self-Review

**Spec coverage** — frontend slices map to stories (see Story → Task Coverage Map):
- Anonymous shorten (https-default handled server-side; FE shows short URL + 400/422/429 errors) → Tasks 3, 4. ✔
- Custom alias (alias input; 409 taken/reserved surfaced; 400 invalid surfaced) → Task 3. ✔
- Register (success + 409 dup + error surfacing) → Task 5. ✔
- Login/logout (token pair stored, generic 401, 429 surfaced, logout clears + revokes via API, NavBar reflects state, guard redirects) → Tasks 2, 6, 7. ✔
- Dashboard list/search/paginate (owner-scoped via Bearer token; 401 → refresh-or-redirect; search by destination/alias; pagination) → Task 8. ✔
- Account association & duplicate policy (authenticated shorten sends token; `new_code` toggle forces distinct code) → Tasks 8, 9. ✔
- Deactivate/delete (row actions; cache invalidation via query refetch; status reflects) → Task 9. ✔

**Auth/refresh** — `apiFetch` injects the access token and refreshes once on 401 (Task 2 test proves the retry + token swap). Logout calls `/api/auth/logout` then clears local tokens. RequireAuth guards `/dashboard`.

**Type consistency** — `LinkOut`/`LinkListOut`/`TokenPair`/`ApiException` defined once in `types.ts` and used everywhere; `apiFetch<T>(path, opts)` signature stable across all hooks; `ShortenForm` props `{ onCreated?, showNewCode? }` — both optional, so Home (Task 4) and the early ShortenForm tests (Task 3) keep working after Task 9 adds `showNewCode`. `useLinks(query, page, pageSize)` and `['links', ...]` query key consistent with the invalidations in `useLinkMutations` and `DashboardPage.refresh`.

**Placeholder scan** — no TBD / "add error handling" / "similar to". Every code step shows complete code. Forward-referenced files (`DashboardPage`, `useLinkMutations`) have explicit stub-now/replace-later instructions so each task compiles when executed in order.

**Backend contract match** — every endpoint, payload field, status code, and error body shape used by the FE matches the backend plan's contract block at the top of this document.
