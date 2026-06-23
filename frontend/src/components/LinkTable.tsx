import { LinkOut } from '../api/types';

interface Props {
  links: LinkOut[];
  onDeactivate: (id: number) => void;
  onReactivate: (id: number) => void;
  onDelete: (id: number) => void;
}

export function LinkTable({ links, onDeactivate, onReactivate, onDelete }: Props) {
  if (links.length === 0) return <p className="empty">No links yet. Shorten one above to get started.</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Short URL</th>
            <th>Destination</th>
            <th>Created</th>
            <th>Clicks</th>
            <th>Status</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {links.map((l) => (
            <tr key={l.id}>
              <td><a href={l.short_url}>{l.short_url}</a></td>
              <td className="muted">{l.destination}</td>
              <td className="muted">{new Date(l.created_at).toLocaleDateString()}</td>
              <td>{l.click_count}</td>
              <td><span className={`badge ${l.status}`}>{l.status}</span></td>
              <td>
                <div className="row-actions">
                  {l.status === 'deactivated' ? (
                    <button type="button" className="secondary small" onClick={() => onReactivate(l.id)}>
                      Reactivate
                    </button>
                  ) : (
                    <button type="button" className="secondary small" onClick={() => onDeactivate(l.id)}>
                      Deactivate
                    </button>
                  )}
                  <button type="button" className="danger small" onClick={() => onDelete(l.id)}>Delete</button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
