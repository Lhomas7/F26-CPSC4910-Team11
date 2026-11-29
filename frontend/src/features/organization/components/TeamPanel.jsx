import { useCallback, useState } from 'react';

import { createTeamMember, getTeam, setTeamMemberActive, updateTeamMember } from 'api';
import ConfirmPasswordDialog from 'components/feedback/ConfirmPasswordDialog';
import Modal from 'components/feedback/Modal';
import StatePanel from 'components/feedback/StatePanel';
import PasswordInput from 'components/forms/PasswordInput';
import useApiRequest from 'hooks/useApiRequest';

const FIELDS = [
  ['first_name', 'First name', 'text', 'given-name'],
  ['last_name', 'Last name', 'text', 'family-name'],
  ['email', 'Email', 'email', 'email'],
];

function firstError(error, field) {
  const value = error.data?.[field];
  return Array.isArray(value) ? value[0] : value;
}

/**
 * Add a teammate, or edit one (`member` set). Adding always needs your
 * password; editing needs it only when the email changes, since the email
 * controls password resets.
 */
function TeammateDialog({ member, onSaved, onCancel }) {
  const [form, setForm] = useState({
    first_name: member?.first_name || '',
    last_name: member?.last_name || '',
    email: member?.email || '',
  });
  const [password, setPassword] = useState('');
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const editing = Boolean(member);
  const emailChanged =
    editing && form.email.trim().toLowerCase() !== (member.email || '').toLowerCase();
  const needsPassword = !editing || emailChanged;

  const submit = async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(FIELDS.map(([name]) => [name, form[name].trim()]));
    const nextErrors = {};
    if (!values.first_name) nextErrors.first_name = 'Enter a first name.';
    if (!values.last_name) nextErrors.last_name = 'Enter a last name.';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email)) nextErrors.email = 'Enter a valid email.';
    if (needsPassword && !password) nextErrors.current_password = 'Enter your current password.';
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length) return;

    let body = values;
    if (editing) {
      body = Object.fromEntries(
        Object.entries(values).filter(([name, value]) =>
          name === 'email' ? emailChanged : value !== member[name],
        ),
      );
      if (!Object.keys(body).length) {
        onCancel();
        return;
      }
    }
    if (needsPassword) body = { ...body, current_password: password };

    setBusy(true);
    try {
      const saved = editing
        ? await updateTeamMember(member.id, body)
        : await createTeamMember(body);
      onSaved(saved);
    } catch (error) {
      const fieldErrors = Object.fromEntries(
        [...FIELDS.map(([name]) => name), 'current_password']
          .map((name) => [name, firstError(error, name)])
          .filter(([, message]) => message),
      );
      setErrors(
        Object.keys(fieldErrors).length
          ? fieldErrors
          : { detail: firstError(error, 'detail') || error.message || 'That did not work.' },
      );
      setBusy(false);
    }
  };

  return (
    <Modal
      title={editing ? `Edit ${member.name}` : 'Add a teammate'}
      onClose={busy ? undefined : onCancel}
      actions={
        <>
          <button className="button button-large" type="button" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
          <button
            className="button button-large button-primary"
            type="submit"
            form="teammate-form"
            disabled={busy}
          >
            {busy ? 'Saving…' : editing ? 'Save changes' : 'Add teammate'}
          </button>
        </>
      }
    >
      <form id="teammate-form" className="teammate-form" onSubmit={submit} noValidate>
        {!editing && (
          <p>They&apos;ll get an email with their username and a link to choose a password.</p>
        )}
        {errors.detail && (
          <p className="banner banner-error" role="alert">
            {errors.detail}
          </p>
        )}
        {FIELDS.map(([name, label, type, autoComplete], index) => (
          <div className="teammate-field" key={name}>
            <label htmlFor={`teammate-${name}`}>{label}</label>
            <input
              id={`teammate-${name}`}
              type={type}
              autoComplete={editing ? 'off' : autoComplete}
              maxLength={name === 'email' ? 254 : 150}
              value={form[name]}
              disabled={busy}
              aria-invalid={Boolean(errors[name])}
              aria-describedby={errors[name] ? `teammate-${name}-error` : undefined}
              onChange={(event) => {
                const { value } = event.target;
                setForm((current) => ({ ...current, [name]: value }));
                setErrors((current) => ({ ...current, [name]: undefined }));
              }}
              data-autofocus={index === 0 ? true : undefined}
            />
            {errors[name] && (
              <small className="error" id={`teammate-${name}-error`}>
                {errors[name]}
              </small>
            )}
          </div>
        ))}
        {needsPassword && (
          <div className="teammate-field">
            <label htmlFor="teammate-password">Your current password</label>
            <PasswordInput
              id="teammate-password"
              label="Current password"
              autoComplete="current-password"
              value={password}
              disabled={busy}
              onChange={(event) => setPassword(event.target.value)}
            />
            {errors.current_password && (
              <small className="error" role="alert">
                {errors.current_password}
              </small>
            )}
          </div>
        )}
      </form>
    </Modal>
  );
}

/** The sponsor users at this company, with a way to turn off a former employee's account. */
export default function TeamPanel() {
  const {
    data: team,
    status,
    error,
    reload,
    setData,
  } = useApiRequest(useCallback(() => getTeam(), []));
  const [target, setTarget] = useState(null);
  const [editing, setEditing] = useState(null);
  const [notice, setNotice] = useState('');

  const saved = (member) => {
    const isNew = editing === 'new';
    setData((current) =>
      isNew ? [...current, member] : current.map((row) => (row.id === member.id ? member : row)),
    );
    setNotice(
      isNew
        ? `${member.name} was added. They'll get an email to choose a password.`
        : `Saved ${member.name}.`,
    );
    setEditing(null);
  };

  const confirm = async (password) => {
    const updated = await setTeamMemberActive(target.id, !target.is_active, password);
    setData((current) => current.map((member) => (member.id === updated.id ? updated : member)));
    setNotice(
      updated.is_active
        ? `${updated.name} can sign in again.`
        : `${updated.name} can no longer sign in.`,
    );
    setTarget(null);
  };

  if (status === 'error' || status === 'forbidden' || status === 'not-found') {
    return (
      <StatePanel tone="error" title="Your team couldn't be loaded">
        <p>{error.message}</p>
        <button className="button button-primary" type="button" onClick={reload}>
          Try again
        </button>
      </StatePanel>
    );
  }

  return (
    <section className="card organization-card" aria-labelledby="team-heading">
      <header>
        <h2 id="team-heading">Sponsor team</h2>
        <p>
          Add the people who run your program, and turn off the account of anyone who has left your
          company so they can no longer sign in.
        </p>
      </header>
      {team && (
        <div className="organization-team-actions">
          <button
            className="button button-primary"
            type="button"
            onClick={() => {
              setNotice('');
              setEditing('new');
            }}
          >
            Add teammate
          </button>
        </div>
      )}
      {notice && (
        <p className="banner banner-success" role="status">
          {notice}
        </p>
      )}
      {!team ? (
        <p>Loading your team…</p>
      ) : (
        <ul className="organization-team">
          {team.map((member) => (
            <li key={member.id}>
              <div>
                <strong>{member.name}</strong>
                <small>
                  @{member.username}
                  {member.email ? ` · ${member.email}` : ''}
                </small>
              </div>
              <span className={`organization-badge${member.is_active ? '' : ' is-off'}`}>
                {member.is_active ? 'Active' : 'Deactivated'}
              </span>
              {member.is_self ? (
                <small>This is you</small>
              ) : (
                <span className="organization-team-buttons">
                  <button
                    className="button"
                    type="button"
                    onClick={() => {
                      setNotice('');
                      setEditing(member);
                    }}
                    aria-label={`Edit ${member.name}`}
                  >
                    Edit
                  </button>
                  <button
                    className="button"
                    type="button"
                    onClick={() => {
                      setNotice('');
                      setTarget(member);
                    }}
                    aria-label={`${member.is_active ? 'Deactivate' : 'Reactivate'} ${member.name}`}
                  >
                    {member.is_active ? 'Deactivate' : 'Reactivate'}
                  </button>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {editing && (
        <TeammateDialog
          member={editing === 'new' ? null : editing}
          onSaved={saved}
          onCancel={() => setEditing(null)}
        />
      )}
      {target && (
        <ConfirmPasswordDialog
          title={target.is_active ? `Deactivate ${target.name}?` : `Reactivate ${target.name}?`}
          message={
            target.is_active
              ? `${target.name} will no longer be able to sign in. You can reactivate the account later.`
              : `${target.name} will be able to sign in again.`
          }
          confirmLabel={target.is_active ? 'Deactivate account' : 'Reactivate account'}
          onConfirm={confirm}
          onCancel={() => setTarget(null)}
        />
      )}
    </section>
  );
}
