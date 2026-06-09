import { useMutation } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { LinkOut } from '../api/types';

interface ShortenInput {
  url: string;
  alias?: string;
  new_code?: boolean;
}

export function useShorten() {
  return useMutation<LinkOut, Error, ShortenInput>({
    mutationFn: (input) => apiFetch<LinkOut>('/api/shorten', { method: 'POST', body: input, auth: true }),
  });
}
