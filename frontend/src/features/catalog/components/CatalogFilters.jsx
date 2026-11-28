import StatePanel from 'components/feedback/StatePanel';
import { SearchIcon } from 'components/primitives/Icons';

const AVAILABILITY_CHIPS = [
  ['', 'All'],
  ['available', 'Available'],
  ['unavailable', 'Out of stock'],
];

function describeFilters(search) {
  const kind =
    search.availability === 'available'
      ? 'available '
      : search.availability === 'unavailable'
        ? 'out-of-stock '
        : '';
  return { kind, term: search.q ? ` matching “${search.q}”` : '' };
}

/** Catalog search and availability filter, shared by every catalog page. */
export default function CatalogFilters({ search, count, noun = 'product' }) {
  const { kind, term } = describeFilters(search);
  return (
    <div className="catalog-filters">
      <label className="catalog-search" htmlFor="catalog-search">
        <SearchIcon className="catalog-search-icon" size={15} />
        <span className="sr-only">Search {noun}s</span>
        <input
          id="catalog-search"
          type="search"
          aria-label={`Search ${noun}s`}
          placeholder={`Search by ${noun} name`}
          maxLength={100}
          value={search.input}
          onChange={(event) => search.setInput(event.target.value)}
        />
      </label>
      <div className="catalog-availability" role="group" aria-label="Filter by availability">
        {AVAILABILITY_CHIPS.map(([value, label]) => (
          <button
            key={value || 'all'}
            className="chip"
            type="button"
            aria-pressed={search.availability === value}
            onClick={() => search.setAvailability(value)}
          >
            <span className="chip-content">{label}</span>
          </button>
        ))}
      </div>
      <p className="catalog-count" aria-live="polite">
        {count} {kind}
        {count === 1 ? noun : `${noun}s`}
        {term}
      </p>
    </div>
  );
}

/** The empty state when the filters match nothing; it never claims the catalog is empty. */
export function CatalogNoMatches({ search, noun = 'product' }) {
  const { kind } = describeFilters(search);
  const both = search.q && search.availability;
  const title = search.q
    ? `No ${kind}${noun}s match “${search.q}”`
    : `No ${kind}${noun}s right now`;
  return (
    <StatePanel title={title}>
      <p>Try a different name or filter, or clear them to see the whole catalog.</p>
      <button className="button" type="button" onClick={search.clear}>
        {both ? 'Clear search and filters' : search.q ? 'Clear search' : 'Show all'}
      </button>
    </StatePanel>
  );
}
