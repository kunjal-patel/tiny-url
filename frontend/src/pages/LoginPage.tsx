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
      <div className="card card-narrow">
        <h1>Log in</h1>
        <p className="muted" style={{ marginTop: 0 }}>Welcome back. Sign in to manage your links.</p>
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
        <p className="muted" style={{ marginBottom: 0 }}>No account? <Link to="/register">Register</Link></p>
      </div>
    </main>
  );
}
