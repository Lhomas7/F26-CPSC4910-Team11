import { useState } from 'react';

import { updateDriverProfile } from 'api';
import Modal from 'components/feedback/Modal';

const FIELDS = [
  ['name', 'Name', 'text', 200, 'Shown to the driver and all of their sponsors.'],
  ['phone_number', 'Phone', 'tel', 30, 'Include the country code outside the US.'],
  ['employee_id', 'Employee ID', 'text', 50, 'Only your organization sees this.'],
  ['vehicle', 'Vehicle or route', 'text', 100, 'Only your organization sees this.'],
  ['hire_date', 'Hire date', 'date', undefined, 'Only your organization sees this.'],
];

function toForm(driver) {
  return Object.fromEntries(FIELDS.map(([name]) => [name, driver[name] || '']));
}

/** Edit a driver's name and phone, plus the details only this organization keeps. */
export default function EditDriverDialog({ driver, onSaved, onCancel }) {
  const [initial] = useState(() => toForm(driver));
  const [form, setForm] = useState(initial);
  const [errors, setErrors] = useState({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    const changes = Object.fromEntries(
      Object.entries(form)
        .filter(([name, value]) => value !== initial[name])
        .map(([name, value]) => [name, name === 'hire_date' && !value ? null : value]),
    );
    if (Object.keys(changes).length === 0) {
      onCancel();
      return;
    }
    if ('name' in changes && !changes.name.trim()) {
      setErrors({ name: 'Name is required.' });
      return;
    }
    setBusy(true);
    setErrors({});
    setError('');
    try {
      onSaved(await updateDriverProfile(driver.id, changes));
    } catch (requestError) {
      const data = requestError.data || {};
      const fieldErrors = {};
      FIELDS.forEach(([name]) => {
        if (Array.isArray(data[name])) fieldErrors[name] = data[name].join(' ');
      });
      setErrors(fieldErrors);
      if (Object.keys(fieldErrors).length === 0)
        setError(requestError.message || 'The details could not be saved.');
      setBusy(false);
    }
  };

  return (
    <Modal
      title={`Edit ${driver.name}`}
      onClose={busy ? undefined : onCancel}
      className="remove-driver-dialog edit-driver-dialog"
      actions={
        <>
          <button className="button button-large" type="button" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
          <button
            className="button button-large button-primary"
            type="submit"
            form="edit-driver-form"
            disabled={busy}
          >
            {busy ? 'Saving…' : 'Save details'}
          </button>
        </>
      }
    >
      <form id="edit-driver-form" onSubmit={submit} noValidate>
        {error && (
          <p className="banner banner-error" role="alert">
            {error}
          </p>
        )}
        {FIELDS.map(([name, label, type, maxLength, hint], index) => (
          <div className="edit-driver-field" key={name}>
            <label htmlFor={`edit-driver-${name}`}>{label}</label>
            <input
              id={`edit-driver-${name}`}
              type={type}
              value={form[name]}
              maxLength={maxLength}
              onChange={(event) => {
                const { value } = event.target;
                setForm((current) => ({ ...current, [name]: value }));
                setErrors((current) => ({ ...current, [name]: undefined }));
              }}
              aria-invalid={Boolean(errors[name])}
              aria-describedby={`edit-driver-${name}-hint`}
              disabled={busy}
              data-autofocus={index === 0 ? true : undefined}
            />
            <small id={`edit-driver-${name}-hint`} className={errors[name] ? 'error' : ''}>
              {errors[name] || hint}
            </small>
          </div>
        ))}
      </form>
    </Modal>
  );
}
