import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { LinkListOut } from '../api/types';

export function useLinks(query: string, page: number, pageSize = 10) {
  return useQuery<LinkListOut>({
    queryKey: ['links', query, page, pageSize],
    queryFn: () => {
      const params = new URLSearchParams();
      if (query) params.set('q', query);
      params.set('page', String(page));
      params.set('page_size', String(pageSize));
      return apiFetch<LinkListOut>(`/api/links?${params.toString()}`, { auth: true });
    },
  });
}
