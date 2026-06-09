import { FormEvent, useState } from 'react';
import { useShorten } from '../hooks/useShorten';
import { ApiException } from '../api/types';

export function ShortenForm({ onCreated }: { onCreated?: () => void }) {
  const [url, setUrl] = useState('');
  const [alias, setAlias] = useState('');
  const mutation = useShorten();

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
      { url: url.trim(), alias: alias.trim() || undefined },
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
      <button type="submit" disabled={mutation.isPending}>
        {mutation.isPending ? 'Shortening…' : 'Shorten'}
      </button>

      {mutation.isError && <p role="alert">{errorMessage(mutation.error)}</p>}
      {mutation.isSuccess && (
        <p>
          Short URL:{' '}
          <a href={mutation.data.short_url}>{mutation.data.short_url}</a>
        </p>
      )}
    </form>
  );
}
