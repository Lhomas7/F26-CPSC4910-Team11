import { useState } from 'react';

import { setUserPassword } from 'api';
import PasswordInput from 'components/forms/PasswordInput';
import { validatePassword } from 'utils/accountValidation';

const EMPTY = { password: '', password_confirm: '', current_password: '' };

function firstError(data, field) {
  const value = data?.[field];
  return Array.isArray(value) ? value[0] : value;
}

/**
 * An administrator chooses a new password for another account. They confirm
 * with their own password; the account is then signed out everywhere and the
 * owner is notified.
 */
export default function SetPasswordPanel({ userId, name, username, email }) {
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');

  const close = () => {
    setOpen(false);
    setValues(EMPTY);
    setErrors({});
  };

  const change = (field) => (event) => {
    setValues((current) => ({ ...current, [field]: event.target.value }));
    setErrors((current) => ({ ...current, [field]: undefined, detail: undefined }));
  };

  const submit = async (event) => {
    event.preventDefault();
    const nextErrors = {
      password: validatePassword(values.password, { username, email }) || undefined,
      password_confirm:
        values.password_confirm !== values.password ? 'Passwords do not match.' : undefined,
      current_password: values.current_password
        ? undefined
        : 'Enter your own password to continue.',
    };
    if (Object.values(nextErrors).some(Boolean)) {
      setErrors(nextErrors);
      return;
    }
    setBusy(true);
    try {
      const result = await setUserPassword(userId, values);
      close();
      setNotice(result.detail || `${name}'s password was changed.`);
    } catch (requestError) {
      const data = requestError.data || {};
      setErrors({
        password: firstError(data, 'password'),
        password_confirm: firstError(data, 'password_confirm'),
        current_password: firstError(data, 'current_password'),
        detail: firstError(data, 'detail') || requestError.message,
      });
    } finally {
      setBusy(false);
      setValues((current) => ({ ...current, current_password: '' }));
    }
  };

  const field = (id, key, label, autoComplete) => (
    <div className="set-password-field">
      <label htmlFor={id}>{label}</label>
      <PasswordInput
        id={id}
        label={label}
        value={values[key]}
        onChange={change(key)}
        autoComplete={autoComplete}
        disabled={busy}
        aria-invalid={Boolean(errors[key])}
        aria-describedby={errors[key] ? `${id}-error` : undefined}
      />
      {errors[key] && (
        <small className="set-password-error" id={`${id}-error`}>
          {errors[key]}
        </small>
      )}
    </div>
  );

  return (
    <section className="card set-password-panel" aria-labelledby="set-password-heading">
      <h2 id="set-password-heading">Set password</h2>
      <p>
        Choose a new password for {name}. They will be signed out on every device and notified by
        email. Share the new password with them through a trusted channel.
      </p>
      {notice && (
        <p className="banner banner-success" role="status">
          {notice}
        </p>
      )}
      {!open ? (
        <button
          className="button"
          type="button"
          onClick={() => {
            setNotice('');
            setOpen(true);
          }}
        >
          Set a new password
        </button>
      ) : (
        <form className="set-password-form" onSubmit={submit} noValidate>
          {errors.detail && (
            <p className="banner banner-error" role="alert">
              {errors.detail}
            </p>
          )}
          {field('set-password-new', 'password', 'New password', 'new-password')}
          {field(
            'set-password-confirm',
            'password_confirm',
            'Confirm new password',
            'new-password',
          )}
          {field('set-password-own', 'current_password', 'Your password', 'current-password')}
          <div className="set-password-actions">
            <button className="button" type="button" onClick={close} disabled={busy}>
              Cancel
            </button>
            <button className="button button-primary" type="submit" disabled={busy}>
              {busy ? 'Saving…' : 'Save new password'}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
