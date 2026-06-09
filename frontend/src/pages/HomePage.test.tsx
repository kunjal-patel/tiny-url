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
