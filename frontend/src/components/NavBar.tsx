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
