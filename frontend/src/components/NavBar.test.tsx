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
