import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../api/client';
import { LinkOut } from '../api/types';

export function useDeactivateLink() {
  const qc = useQueryClient();
  return useMutation<LinkOut, Error, number>({
    mutationFn: (id) => apiFetch<LinkOut>(`/api/links/${id}/deactivate`, { method: 'POST', auth: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['links'] }),
  });
}

export function useReactivateLink() {
  const qc = useQueryClient();
  return useMutation<LinkOut, Error, number>({
    mutationFn: (id) => apiFetch<LinkOut>(`/api/links/${id}/reactivate`, { method: 'POST', auth: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['links'] }),
  });
}

export function useDeleteLink() {
  const qc = useQueryClient();
  return useMutation<void, Error, number>({
    mutationFn: (id) => apiFetch<void>(`/api/links/${id}`, { method: 'DELETE', auth: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['links'] }),
  });
}
