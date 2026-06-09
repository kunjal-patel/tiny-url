export function SearchBar({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <input
      type="search"
      aria-label="Search links"
      placeholder="Search by destination or alias"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}
