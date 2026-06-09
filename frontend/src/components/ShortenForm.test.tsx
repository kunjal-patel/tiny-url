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
