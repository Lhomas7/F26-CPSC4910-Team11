import StatePanel from 'components/feedback/StatePanel';
import { SearchIcon } from 'components/primitives/Icons';

/** Catalog search, shared by every catalog page, with the matching product count. */
export default function CatalogFilters({ search, count, noun = 'product' }) {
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
      <p className="catalog-count" aria-live="polite">
        {count} {count === 1 ? noun : `${noun}s`}
        {search.q ? ` matching “${search.q}”` : ''}
      </p>
    </div>
  );
}

/** The empty state when a search matches nothing; it never claims the catalog is empty. */
export function CatalogNoMatches({ search, noun = 'product' }) {
  return (
    <StatePanel title={`No ${noun}s match “${search.q}”`}>
      <p>Try a different name, or clear the search to see the whole catalog.</p>
      <button className="button" type="button" onClick={search.clear}>
        Clear search
      </button>
    </StatePanel>
  );
}
