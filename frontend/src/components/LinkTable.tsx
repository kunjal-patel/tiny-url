import { LinkOut } from '../api/types';

interface Props {
  links: LinkOut[];
  onDeactivate: (id: number) => void;
  onDelete: (id: number) => void;
}

export function LinkTable({ links, onDeactivate, onDelete }: Props) {
  if (links.length === 0) return <p>No links yet.</p>;
  return (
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
            <td>{l.destination}</td>
            <td>{new Date(l.created_at).toLocaleDateString()}</td>
            <td>{l.click_count}</td>
            <td>{l.status}</td>
            <td>
              <button type="button" onClick={() => onDeactivate(l.id)} disabled={l.status === 'deactivated'}>
                Deactivate
              </button>
              <button type="button" onClick={() => onDelete(l.id)}>Delete</button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
