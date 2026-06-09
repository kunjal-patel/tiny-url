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
