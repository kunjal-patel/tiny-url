import { ShortenForm } from '../components/ShortenForm';

export function HomePage() {
  return (
    <main>
      <h1>Shorten a URL</h1>
      <p>Paste a long link and get a short one. No account needed.</p>
      <ShortenForm />
    </main>
  );
}
