import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ShortenForm } from '../components/ShortenForm';
import { SearchBar } from '../components/SearchBar';
import { Pagination } from '../components/Pagination';
import { LinkTable } from '../components/LinkTable';
import { useLinks } from '../hooks/useLinks';
import { useDeactivateLink, useReactivateLink, useDeleteLink } from '../hooks/useLinkMutations';

const PAGE_SIZE = 10;

export function DashboardPage() {
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const queryClient = useQueryClient();
  const { data, isLoading } = useLinks(query, page, PAGE_SIZE);
  const deactivate = useDeactivateLink();
  const reactivate = useReactivateLink();
  const del = useDeleteLink();

  function refresh() {
    queryClient.invalidateQueries({ queryKey: ['links'] });
  }

  return (
    <main>
      <h1>My links</h1>
      <p className="muted" style={{ marginTop: 0 }}>Create, search, and manage your shortened links.</p>

      <div className="card">
        <ShortenForm onCreated={refresh} showNewCode />
      </div>

      <div className="toolbar">
        <SearchBar
          value={query}
          onChange={(v) => {
            setQuery(v);
            setPage(1);
          }}
        />
      </div>

      {isLoading ? (
        <p className="empty">Loading…</p>
      ) : (
        <>
          <LinkTable
            links={data?.items ?? []}
            onDeactivate={(id) => deactivate.mutate(id)}
            onReactivate={(id) => reactivate.mutate(id)}
            onDelete={(id) => del.mutate(id)}
          />
          <Pagination page={page} total={data?.total ?? 0} pageSize={PAGE_SIZE} onPage={setPage} />
        </>
      )}
    </main>
  );
}
