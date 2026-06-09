import { FormEvent, useState } from 'react';
import { useShorten } from '../hooks/useShorten';
import { ApiException } from '../api/types';

export function ShortenForm({ onCreated, showNewCode = false }: { onCreated?: () => void; showNewCode?: boolean }) {
  const [url, setUrl] = useState('');
  const [alias, setAlias] = useState('');
  const [newCode, setNewCode] = useState(false);
  const [copied, setCopied] = useState(false);
  const mutation = useShorten();

  function copy(text: string) {
    navigator.clipboard?.writeText(text).then(
      () => {
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      },
      () => {},
    );
  }

  function errorMessage(err: unknown): string {
    if (err instanceof ApiException) {
      if (err.status === 429) {
        return `Too many requests. Try again in ${err.retryAfter ?? 'a few'} seconds.`;
      }
      return err.message;
    }
    return 'Something went wrong.';
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    mutation.mutate(
      { url: url.trim(), alias: alias.trim() || undefined, new_code: newCode || undefined },
      {
        onSuccess: () => {
          setUrl('');
          setAlias('');
          onCreated?.();
        },
      },
    );
  }

  return (
    <form onSubmit={handleSubmit}>
      <label>
        Long URL
        <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/page" />
      </label>
      <label>
        Custom alias (optional)
        <input value={alias} onChange={(e) => setAlias(e.target.value)} placeholder="my-brand" />
      </label>
      {showNewCode && (
        <label className="inline">
          <input type="checkbox" checked={newCode} onChange={(e) => setNewCode(e.target.checked)} />
          Force a new code (skip de-duplication)
        </label>
      )}
      <button type="submit" disabled={mutation.isPending}>
        {mutation.isPending ? 'Shortening…' : 'Shorten'}
      </button>

      {mutation.isError && <p role="alert">{errorMessage(mutation.error)}</p>}
      {mutation.isSuccess && (
        <p className="result">
          <span className="result-label">Short URL:</span>
          <a href={mutation.data.short_url}>{mutation.data.short_url}</a>
          <button type="button" className="secondary small" onClick={() => copy(mutation.data.short_url)}>
            {copied ? 'Copied!' : 'Copy'}
          </button>
        </p>
      )}
    </form>
  );
}
