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

  it('deactivates a link from the table', async () => {
    renderDash();
    await userEvent.type(screen.getByLabelText(/long url/i), 'https://kill.example');
    await userEvent.click(screen.getByRole('button', { name: /^shorten$/i }));
    await screen.findByText('https://kill.example');
    await userEvent.click(screen.getByRole('button', { name: /deactivate/i }));
    expect(await screen.findByText(/deactivated/i)).toBeInTheDocument();
  });

  it('reactivates a deactivated link from the table', async () => {
    renderDash();
    await userEvent.type(screen.getByLabelText(/long url/i), 'https://revive.example');
    await userEvent.click(screen.getByRole('button', { name: /^shorten$/i }));
    await screen.findByText('https://revive.example');

    await userEvent.click(screen.getByRole('button', { name: /deactivate/i }));
    // Once deactivated, a Reactivate button appears in its place.
    const reactivateBtn = await screen.findByRole('button', { name: /reactivate/i });
    await userEvent.click(reactivateBtn);

    // Status badge returns to active and the Deactivate button comes back.
    expect(await screen.findByText(/^active$/i)).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: /deactivate/i })).toBeInTheDocument();
  });
});
