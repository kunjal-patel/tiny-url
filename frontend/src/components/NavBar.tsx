import { Link } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';

export function NavBar() {
  const { isAuthenticated, logout } = useAuth();
  return (
    <nav>
      <Link to="/" className="brand">
        <span className="brand-mark">🔗</span>
        Short.ly
      </Link>
      {isAuthenticated ? (
        <>
          <Link to="/dashboard">Dashboard</Link>
          <button type="button" className="secondary small" onClick={() => logout()}>Log out</button>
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
