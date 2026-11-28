import { useCallback, useEffect, useState } from 'react';

import { getPointLimits, updatePointLimits } from 'api';
import StatePanel from 'components/feedback/StatePanel';
import useApiRequest from 'hooks/useApiRequest';

const MAX_LIMIT = 1_000_000;
const LIMIT_ERROR = `Enter a whole number from 1 to ${MAX_LIMIT.toLocaleString()}, or leave it blank.`;

/** '' is no limit (null); anything else must be a whole number in range, or undefined. */
function parseLimit(value) {
  const trimmed = value.trim();
  if (!trimmed) return null;
  if (!/^\d+$/.test(trimmed)) return undefined;
  const limit = Number(trimmed);
  return limit >= 1 && limit <= MAX_LIMIT ? limit : undefined;
}

function fieldError(error, field) {
  const value = error.data?.[field];
  return Array.isArray(value) ? value.join(' ') : value;
}

/** The smallest and largest number of points a sponsor can award or deduct at once. */
export default function PointLimitsPanel() {
  const {
    data: limits,
    status,
    error: loadError,
    reload,
    setData,
  } = useApiRequest(useCallback(() => getPointLimits(), []));
  const [minValue, setMinValue] = useState('');
  const [maxValue, setMaxValue] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [errors, setErrors] = useState({});

  useEffect(() => {
    if (!limits) return;
    setMinValue(limits.min_points_per_transaction?.toString() ?? '');
    setMaxValue(limits.max_points_per_transaction?.toString() ?? '');
  }, [limits]);

  if (status === 'error' || status === 'forbidden' || status === 'not-found') {
    return (
      <StatePanel tone="error" title="Your point limits couldn't be loaded">
        <p>{loadError.message}</p>
        <button className="button button-primary" type="button" onClick={reload}>
          Try again
        </button>
      </StatePanel>
    );
  }

  const minimum = parseLimit(minValue);
  const maximum = parseLimit(maxValue);
  const unchanged =
    limits &&
    minimum === limits.min_points_per_transaction &&
    maximum === limits.max_points_per_transaction;

  const submit = async (event) => {
    event.preventDefault();
    setNotice('');
    const nextErrors = {};
    if (minimum === undefined) nextErrors.min = LIMIT_ERROR;
    if (maximum === undefined) nextErrors.max = LIMIT_ERROR;
    else if (minimum && maximum !== null && maximum < minimum)
      nextErrors.max = 'The maximum must be at least the minimum.';
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length) return;

    setBusy(true);
    try {
      const saved = await updatePointLimits({
        min_points_per_transaction: minimum,
        max_points_per_transaction: maximum,
      });
      setData(saved);
      setNotice('Saved. New point changes must stay within these limits.');
    } catch (requestError) {
      setErrors({
        min: fieldError(requestError, 'min_points_per_transaction'),
        max:
          fieldError(requestError, 'max_points_per_transaction') ||
          fieldError(requestError, 'detail') ||
          requestError.message,
      });
    } finally {
      setBusy(false);
    }
  };

  const field = (id, label, value, setValue, error, hint) => (
    <div className="organization-field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type="number"
        inputMode="numeric"
        min={1}
        max={MAX_LIMIT}
        step={1}
        placeholder="No limit"
        value={value}
        onChange={(event) => {
          setValue(event.target.value);
          setNotice('');
          setErrors({});
        }}
        disabled={busy}
        aria-invalid={Boolean(error)}
        aria-describedby={`${id}-hint`}
      />
      <small id={`${id}-hint`} className={error ? 'organization-error' : ''}>
        {error || hint}
      </small>
    </div>
  );

  return (
    <form className="card organization-card" onSubmit={submit} noValidate>
      <header>
        <h2>Points per transaction</h2>
        <p>
          The fewest and most points your team can award or deduct in a single change. Leave a field
          blank for no limit. Reward purchases are not affected.
        </p>
      </header>
      {!limits ? (
        <p>Loading your point limits…</p>
      ) : (
        <>
          {field(
            'org-min-points',
            'Minimum points',
            minValue,
            setMinValue,
            errors.min,
            'Smallest award or deduction allowed.',
          )}
          {field(
            'org-max-points',
            'Maximum points',
            maxValue,
            setMaxValue,
            errors.max,
            'Largest award or deduction allowed.',
          )}
          {notice && (
            <p className="banner banner-success" role="status">
              {notice}
            </p>
          )}
          <div>
            <button className="button button-primary" type="submit" disabled={busy || unchanged}>
              {busy ? 'Saving…' : 'Save point limits'}
            </button>
          </div>
        </>
      )}
    </form>
  );
}
