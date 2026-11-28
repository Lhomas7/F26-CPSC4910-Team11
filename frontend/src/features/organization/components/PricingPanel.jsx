import { useCallback, useEffect, useState } from 'react';

import { getPricing, updatePricing } from 'api';
import StatePanel from 'components/feedback/StatePanel';
import useApiRequest from 'hooks/useApiRequest';

const MIN_RATE = 1;
const MAX_RATE = 100000;
const RATE_ERROR = `Enter a whole number from ${MIN_RATE} to ${MAX_RATE.toLocaleString()}.`;

function parseRate(value) {
  const trimmed = value.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const rate = Number(trimmed);
  return rate >= MIN_RATE && rate <= MAX_RATE ? rate : null;
}

/** The sponsor's point exchange rate, which prices every catalog product in points. */
export default function PricingPanel() {
  const {
    data: pricing,
    status,
    error: loadError,
    reload,
    setData,
  } = useApiRequest(useCallback(() => getPricing(), []));
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    if (pricing) setValue(String(pricing.points_per_dollar));
  }, [pricing]);

  if (status === 'error' || status === 'forbidden' || status === 'not-found') {
    return (
      <StatePanel tone="error" title="Your exchange rate couldn't be loaded">
        <p>{loadError.message}</p>
        <button className="button button-primary" type="button" onClick={reload}>
          Try again
        </button>
      </StatePanel>
    );
  }

  const rate = parseRate(value);
  const unchanged = pricing && rate === pricing.points_per_dollar;

  const submit = async (event) => {
    event.preventDefault();
    setNotice('');
    if (rate === null) {
      setError(RATE_ERROR);
      return;
    }
    setBusy(true);
    setError('');
    try {
      const saved = await updatePricing(rate);
      setData(saved);
      setNotice(
        `Saved. Catalog prices now use ${saved.points_per_dollar.toLocaleString()} points per $1.`,
      );
    } catch (requestError) {
      const fieldError = requestError.data?.points_per_dollar;
      setError(Array.isArray(fieldError) ? fieldError.join(' ') : requestError.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="card organization-card" onSubmit={submit} noValidate>
      <header>
        <h2>Point exchange rate</h2>
        <p>
          How many points one US dollar of catalog price costs your drivers. Changing it re-prices
          every product in your catalog right away.
        </p>
      </header>
      {!pricing ? (
        <p>Loading your exchange rate…</p>
      ) : (
        <>
          <div className="organization-field">
            <label htmlFor="org-points-per-dollar">Points per $1</label>
            <input
              id="org-points-per-dollar"
              type="number"
              inputMode="numeric"
              min={MIN_RATE}
              max={MAX_RATE}
              step={1}
              value={value}
              onChange={(event) => {
                setValue(event.target.value);
                setNotice('');
                setError('');
              }}
              disabled={busy}
              aria-invalid={Boolean(error)}
              aria-describedby="org-points-per-dollar-hint"
            />
            <small id="org-points-per-dollar-hint" className={error ? 'organization-error' : ''}>
              {error ||
                (rate === null
                  ? RATE_ERROR
                  : `A $10.00 product costs ${(rate * 10).toLocaleString()} points.`)}
            </small>
          </div>
          {notice && (
            <p className="banner banner-success" role="status">
              {notice}
            </p>
          )}
          <div>
            <button className="button button-primary" type="submit" disabled={busy || unchanged}>
              {busy ? 'Saving…' : 'Save exchange rate'}
            </button>
          </div>
        </>
      )}
    </form>
  );
}
