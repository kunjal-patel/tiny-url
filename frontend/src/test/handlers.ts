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

  http.post('/api/links/:id/reactivate', ({ params }) => {
    const link = links.find((l) => l.id === Number(params.id));
    if (!link) return HttpResponse.json({ error: 'not_found', message: 'Not found.' }, { status: 404 });
    link.status = 'active';
    return HttpResponse.json(link, { status: 200 });
  }),

  http.delete('/api/links/:id', ({ params }) => {
    links = links.filter((l) => l.id !== Number(params.id));
    return new HttpResponse(null, { status: 204 });
  }),
];
