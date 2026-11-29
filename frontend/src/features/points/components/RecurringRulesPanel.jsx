import { useCallback, useState } from 'react';

import { createPointRule, deletePointRule, getPointRules, updatePointRule } from 'api';
import { Skeleton } from 'components/feedback';
import SelectMenu from 'components/forms/SelectMenu';
import useApiRequest from 'hooks/useApiRequest';

const MAX_POINTS = 1_000_000;
const FREQUENCIES = [
  { value: 'daily', label: 'Daily' },
  { value: 'weekly', label: 'Weekly' },
  { value: 'monthly', label: 'Monthly' },
];
const FREQUENCY_TEXT = { daily: 'every day', weekly: 'every week', monthly: 'every month' };

function firstError(error, field) {
  const value = error.data?.[field];
  return Array.isArray(value) ? value[0] : value;
}

const signed = (points) => (points > 0 ? `+${points.toLocaleString()}` : points.toLocaleString());

function validate(points, reason) {
  const errors = {};
  const value = Number(points);
  if (!/^-?\d+$/.test(points.trim()) || value === 0 || Math.abs(value) > MAX_POINTS) {
    errors.points = `Enter a whole number other than 0, up to ${MAX_POINTS.toLocaleString()}. Use a minus sign to deduct.`;
  }
  const cleaned = reason.trim().replace(/\s+/g, ' ');
  if (!cleaned) errors.reason = 'Enter a reason drivers will see in their history.';
  return { errors, values: { points: value, reason: cleaned } };
}

function RuleForm({ onSave }) {
  const [points, setPoints] = useState('');
  const [reason, setReason] = useState('');
  const [frequency, setFrequency] = useState('monthly');
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    const { errors: nextErrors, values } = validate(points, reason);
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length) return;
    setSaving(true);
    try {
      await onSave({ ...values, frequency });
      setPoints('');
      setReason('');
    } catch (error) {
      setErrors({
        points: firstError(error, 'points'),
        reason: firstError(error, 'reason'),
        detail:
          firstError(error, 'non_field_errors') ||
          (!error.data?.points && !error.data?.reason
            ? error.message || 'The automatic award could not be saved.'
            : undefined),
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <form
      className="points-rule-form"
      aria-label="Add an automatic award"
      onSubmit={submit}
      noValidate
    >
      <div className="points-behavior-field">
        <label htmlFor="rule-points">Points</label>
        <input
          id="rule-points"
          type="text"
          inputMode="numeric"
          autoComplete="off"
          placeholder="e.g. 50"
          value={points}
          disabled={saving}
          aria-invalid={Boolean(errors.points)}
          aria-describedby={errors.points ? 'rule-points-error' : undefined}
          onChange={(event) => setPoints(event.target.value)}
        />
        {errors.points && (
          <small className="points-field-error" id="rule-points-error">
            {errors.points}
          </small>
        )}
      </div>
      <div className="points-behavior-field">
        <label htmlFor="rule-reason">Reason</label>
        <input
          id="rule-reason"
          type="text"
          maxLength={500}
          placeholder="e.g. Monthly safe driving bonus"
          value={reason}
          disabled={saving}
          aria-invalid={Boolean(errors.reason)}
          aria-describedby={errors.reason ? 'rule-reason-error' : undefined}
          onChange={(event) => setReason(event.target.value)}
        />
        {errors.reason && (
          <small className="points-field-error" id="rule-reason-error">
            {errors.reason}
          </small>
        )}
      </div>
      <div className="points-behavior-field">
        <span className="points-rule-label">How often</span>
        <SelectMenu
          label="How often"
          value={frequency}
          options={FREQUENCIES}
          onChange={setFrequency}
        />
      </div>
      <div className="points-behavior-form-actions">
        <button className="button button-primary" type="submit" disabled={saving}>
          {saving ? 'Saving…' : 'Add'}
        </button>
      </div>
      {errors.detail && (
        <p className="banner banner-error points-behavior-form-error" role="alert">
          {errors.detail}
        </p>
      )}
    </form>
  );
}

/** Lets a sponsor award (or deduct) points to every approved driver on a schedule. */
export default function RecurringRulesPanel() {
  const request = useApiRequest(useCallback(() => getPointRules(), []));
  const { data: rules, setData } = request;
  const [busyId, setBusyId] = useState(null);
  const [notice, setNotice] = useState('');
  const [failure, setFailure] = useState('');

  const add = async (values) => {
    const created = await createPointRule(values);
    setData((current) => [...(current || []), created]);
    setNotice(`Added “${created.reason}”. It runs ${FREQUENCY_TEXT[created.frequency]}.`);
    setFailure('');
  };

  const act = async (rule, change) => {
    setBusyId(rule.id);
    setNotice('');
    setFailure('');
    try {
      if (change === 'remove') {
        await deletePointRule(rule.id);
        setData((current) => current.filter((row) => row.id !== rule.id));
        setNotice(`Removed “${rule.reason}”.`);
      } else {
        const updated = await updatePointRule(rule.id, { is_active: !rule.is_active });
        setData((current) => current.map((row) => (row.id === updated.id ? updated : row)));
        setNotice(`${updated.is_active ? 'Resumed' : 'Paused'} “${updated.reason}”.`);
      }
    } catch (error) {
      setFailure(error.message || 'The automatic award could not be changed.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="card points-card" aria-labelledby="points-rules-heading">
      <div className="points-card-heading">
        <h2 id="points-rules-heading">Automatic awards</h2>
        <p>
          Points added to (or taken from) every approved driver on a schedule, for good performance.
          Each shows in point history as “Automated”, and drivers get their usual points alert.
        </p>
      </div>
      <div className="points-card-body points-behavior-manager">
        {notice && (
          <p className="banner banner-success" role="status">
            {notice}
          </p>
        )}
        {failure && (
          <p className="banner banner-error" role="alert">
            {failure}
          </p>
        )}
        {request.error && !rules ? (
          <div className="points-inline-error" role="alert">
            <div>
              <strong>Automatic awards couldn&apos;t be loaded</strong>
              <p>{request.error.message || 'Try again in a moment.'}</p>
            </div>
            <button className="button" type="button" onClick={request.reload}>
              Try again
            </button>
          </div>
        ) : !rules ? (
          <Skeleton className="points-skeleton points-skeleton-list" />
        ) : (
          <section className="points-behavior-group" aria-label="Automatic awards">
            {rules.length ? (
              <ul>
                {rules.map((rule) => (
                  <li key={rule.id}>
                    <span>
                      {rule.reason}{' '}
                      <small className="points-rule-meta">
                        {FREQUENCY_TEXT[rule.frequency]}
                        {rule.is_active ? '' : ' · Paused'}
                        {rule.last_run_period ? ` · Last ran ${rule.last_run_period}` : ''}
                      </small>
                    </span>
                    <span className={`badge ${rule.points > 0 ? 'badge-success' : 'badge-danger'}`}>
                      {signed(rule.points)} pts
                    </span>
                    <span className="points-behavior-actions">
                      <button
                        className="button"
                        type="button"
                        disabled={busyId === rule.id}
                        aria-label={`${rule.is_active ? 'Pause' : 'Resume'} ${rule.reason}`}
                        onClick={() => act(rule, 'toggle')}
                      >
                        {rule.is_active ? 'Pause' : 'Resume'}
                      </button>
                      <button
                        className="button button-danger-outline"
                        type="button"
                        disabled={busyId === rule.id}
                        aria-label={`Remove ${rule.reason}`}
                        onClick={() => act(rule, 'remove')}
                      >
                        Remove
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="points-behaviors-note">No automatic awards yet.</p>
            )}
            <RuleForm onSave={add} />
          </section>
        )}
      </div>
    </section>
  );
}
