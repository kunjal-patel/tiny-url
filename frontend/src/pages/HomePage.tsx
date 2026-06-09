import { ShortenForm } from '../components/ShortenForm';

export function HomePage() {
  return (
    <main>
      <div className="hero">
        <h1>Shorten a URL</h1>
        <p>Paste a long link and get a short one. No account needed.</p>
      </div>
      <div className="card card-narrow">
        <ShortenForm />
      </div>
    </main>
  );
}
