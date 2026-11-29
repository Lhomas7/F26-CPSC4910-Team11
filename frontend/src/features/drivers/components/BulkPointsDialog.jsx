import { useState } from 'react';

import { adjustDriversPoints } from 'api';
import { announceNotificationsChanged } from 'app/notificationEvents';
import Modal from 'components/feedback/Modal';
import SavedReasons from './SavedReasons';

const MAX_ADJUSTMENT = 1_000_000;
const MAX_REASON_LENGTH = 500;

function firstError(error, field) {
  const value = error.data?.[field];
  return Array.isArray(value) ? value[0] : value;
}

/**
 * Award or deduct the same points, for one reason, for every selected driver.
 * The server applies all of them or none, so a refusal changes nobody.
 */
export default function BulkPointsDialog({ drivers, limits, onDone, onCancel }) {
  const minAmount = limits?.min ?? 1;
  const maxAmount = limits?.max ?? MAX_ADJUSTMENT;
  const [mode, setMode] = useState('award');
  const [amount, setAmount] = useState('');
  const [reason, setReason] = useState('');
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);
  const count = drivers.length;
  const noun = count === 1 ? 'driver' : 'drivers';

  const submit = async (event) => {
    event?.preventDefault();
    const nextErrors = {};
    const numericAmount = Number(amount);
    if (!/^\d+$/.test(amount) || !Number.isSafeInteger(numericAmount) || numericAmount < 1) {
      nextErrors.amount = 'Enter a whole number greater than zero.';
    } else if (numericAmount < minAmount) {
      nextErrors.amount = `Your organization requires at least ${minAmount.toLocaleString()} points per change.`;
    } else if (numericAmount > maxAmount) {
      nextErrors.amount = `Enter ${maxAmount.toLocaleString()} points or fewer.`;
    } else if (mode === 'deduct') {
      const short = drivers.find((driver) => Number(driver.point_balance || 0) < numericAmount);
      if (short)
        nextErrors.amount = `${short.name} only has ${Number(short.point_balance || 0).toLocaleString()} points.`;
    }
    const cleanedReason = reason.trim().replace(/\s+/g, ' ');
    if (!cleanedReason) nextErrors.reason = 'Enter a reason for this adjustment.';
    else if (cleanedReason.length > MAX_REASON_LENGTH)
      nextErrors.reason = `Use ${MAX_REASON_LENGTH} characters or fewer.`;
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length) return;

    setSaving(true);
    try {
      const signed = mode === 'deduct' ? -numericAmount : numericAmount;
      const result = await adjustDriversPoints(
        drivers.map((driver) => driver.id),
        signed,
        cleanedReason,
      );
      announceNotificationsChanged();
      onDone(result, signed, cleanedReason);
    } catch (error) {
      setErrors({
        amount: firstError(error, 'point_change'),
        reason: firstError(error, 'reason'),
        detail:
          firstError(error, 'driver_ids') ||
          (!error.data?.point_change && !error.data?.reason
            ? error.message || 'The points could not be changed.'
            : 'No points were changed.'),
      });
      setSaving(false);
    }
  };

  return (
    <Modal
      className="remove-driver-dialog edit-driver-dialog bulk-points-dialog"
      title={`Adjust points for ${count} ${noun}`}
      onClose={saving ? undefined : onCancel}
      actions={
        <>
          <button className="button" type="button" onClick={onCancel} disabled={saving}>
            Cancel
          </button>
          <button
            className="button button-primary"
            type="submit"
            form="bulk-points-form"
            disabled={saving}
          >
            {saving
              ? 'Saving…'
              : mode === 'deduct'
                ? `Deduct from ${count} ${noun}`
                : `Award ${count} ${noun}`}
          </button>
        </>
      }
    >
      <form id="bulk-points-form" className="bulk-points-form" onSubmit={submit} noValidate>
        <p className="bulk-points-drivers">{drivers.map((driver) => driver.name).join(', ')}</p>
        <div className="bulk-points-mode" role="group" aria-label="Adjustment type">
          {[
            ['award', 'Award points'],
            ['deduct', 'Deduct points'],
          ].map(([value, label]) => (
            <button
              key={value}
              className="chip"
              type="button"
              aria-pressed={mode === value}
              onClick={() => setMode(value)}
            >
              <span className="chip-content">{label}</span>
            </button>
          ))}
        </div>
        <SavedReasons
          mode={mode}
          disabled={saving}
          onPick={({ reason: picked, points }) => {
            setReason(picked);
            setAmount(String(points));
            setErrors({});
          }}
        />
        <div className="edit-driver-field">
          <label htmlFor="bulk-points-amount">Points per driver</label>
          <input
            id="bulk-points-amount"
            type="text"
            inputMode="numeric"
            autoComplete="off"
            value={amount}
            disabled={saving}
            aria-invalid={Boolean(errors.amount)}
            aria-describedby={errors.amount ? 'bulk-points-amount-error' : undefined}
            onChange={(event) => setAmount(event.target.value)}
            data-autofocus
          />
          {errors.amount && (
            <small className="error" id="bulk-points-amount-error">
              {errors.amount}
            </small>
          )}
        </div>
        <div className="edit-driver-field">
          <label htmlFor="bulk-points-reason">Reason</label>
          <textarea
            id="bulk-points-reason"
            rows={3}
            maxLength={MAX_REASON_LENGTH}
            value={reason}
            disabled={saving}
            aria-invalid={Boolean(errors.reason)}
            aria-describedby={errors.reason ? 'bulk-points-reason-error' : undefined}
            onChange={(event) => setReason(event.target.value)}
          />
          {errors.reason && (
            <small className="error" id="bulk-points-reason-error">
              {errors.reason}
            </small>
          )}
        </div>
        <p className="bulk-points-note">
          Every selected driver gets the same change and reason. If any one change can&apos;t be
          made, no driver&apos;s points change.
        </p>
        {errors.detail && (
          <p className="banner banner-error" role="alert">
            {errors.detail}
          </p>
        )}
      </form>
    </Modal>
  );
}
