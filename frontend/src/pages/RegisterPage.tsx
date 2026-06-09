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
        <div className="card card-narrow">
          <h1>Account created</h1>
          <p className="muted">Your account is ready. <Link to="/login">Log in</Link>.</p>
        </div>
      </main>
    );
  }

  return (
    <main>
      <div className="card card-narrow">
        <h1>Create account</h1>
        <p className="muted" style={{ marginTop: 0 }}>Get a dashboard to manage and track your links.</p>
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
        <p className="muted" style={{ marginBottom: 0 }}>Already have an account? <Link to="/login">Log in</Link></p>
      </div>
    </main>
  );
}
