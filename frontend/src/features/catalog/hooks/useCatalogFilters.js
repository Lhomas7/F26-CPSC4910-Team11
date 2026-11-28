import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';

const SEARCH_DELAY_MS = 300;
export const AVAILABILITY_OPTIONS = ['', 'available', 'unavailable'];

function readAvailability(value) {
  return AVAILABILITY_OPTIONS.includes(value) ? value : '';
}

/**
 * Catalog search and availability filter, kept in the URL (?q=, ?availability=)
 * so Back and refresh keep them. Typing updates `input` immediately and `q`
 * follows after a short pause; availability applies at once. Any change
 * starts again from page 1.
 */
export default function useCatalogFilters() {
  const [params, setParams] = useSearchParams();
  const q = (params.get('q') || '').slice(0, 100);
  const availability = readAvailability(params.get('availability') || '');
  const [input, setInput] = useState(q);

  const update = useCallback(
    (changes) => {
      setParams(
        (current) => {
          const next = new URLSearchParams(current);
          Object.entries(changes).forEach(([key, value]) => {
            if (value.trim()) next.set(key, value.trim());
            else next.delete(key);
          });
          next.delete('page');
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  // Follow outside URL changes, such as Back to an earlier search.
  useEffect(() => setInput(q), [q]);

  useEffect(() => {
    if (input.trim() === q) return undefined;
    const timer = setTimeout(() => update({ q: input }), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [input, q, update]);

  const setAvailability = useCallback((value) => update({ availability: value }), [update]);
  const clear = useCallback(() => {
    setInput('');
    update({ q: '', availability: '' });
  }, [update]);

  return {
    q,
    availability,
    active: Boolean(q || availability),
    input,
    setInput,
    setAvailability,
    clear,
  };
}
