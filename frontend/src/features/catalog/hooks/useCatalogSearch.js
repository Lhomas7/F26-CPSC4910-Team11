import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';

const SEARCH_DELAY_MS = 300;

/**
 * A catalog search term kept in the URL (?q=) so Back and refresh keep it.
 * Typing updates `input` immediately; `q` follows after a short pause, and a
 * new search always starts again from page 1.
 */
export default function useCatalogSearch() {
  const [params, setParams] = useSearchParams();
  const q = (params.get('q') || '').slice(0, 100);
  const [input, setInput] = useState(q);

  const commit = useCallback(
    (value) => {
      setParams(
        (current) => {
          const next = new URLSearchParams(current);
          if (value.trim()) next.set('q', value.trim());
          else next.delete('q');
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
    const timer = setTimeout(() => commit(input), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [input, q, commit]);

  const clear = useCallback(() => {
    setInput('');
    commit('');
  }, [commit]);

  return { q, input, setInput, clear };
}
