import { useCallback, useState } from 'react';

import * as api from 'api';
import Modal from 'components/feedback/Modal';
import useApiRequest from 'hooks/useApiRequest';

const FIELDS = [
  { name: 'name', label: 'Organization name', type: 'text', maxLength: 200, required: true },
  {
    name: 'points_per_dollar',
    label: 'Points per dollar',
    type: 'number',
    hint: 'Catalog prices are converted at this rate. 1 to 100,000.',
  },
  {
    name: 'min_points_per_transaction',
    label: 'Smallest point change',
    type: 'number',
    hint: 'Leave blank for no minimum.',
  },
  {
    name: 'max_points_per_transaction',
    label: 'Largest point change',
    type: 'number',
    hint: 'Leave blank for no maximum.',
  },
  { name: 'contact_email', label: 'Contact email', type: 'email', maxLength: 254 },
  { name: 'website', label: 'Website', type: 'url', maxLength: 200 },
];
const NUMBER_FIELDS = new Set([
  'points_per_dollar',
  'min_points_per_transaction',
  'max_points_per_transaction',
]);

function firstError(error, field) {
  const value = error.data?.[field];
  return Array.isArray(value) ? value[0] : value;
}

function toForm(organization) {
  return Object.fromEntries(
    FIELDS.map(({ name }) => [
      name,
      organization?.[name] === null || organization?.[name] === undefined
        ? name === 'points_per_dollar' && !organization
          ? '100'
          : ''
        : String(organization[name]),
    ]),
  );
}

/** Values to send: numbers as numbers, blank limits as null, and only what changed on edit. */
function toPayload(form, organization) {
  const payload = {};
  FIELDS.forEach(({ name }) => {
    const raw = form[name].trim();
    let value = raw;
    if (NUMBER_FIELDS.has(name)) value = raw === '' ? null : Number(raw);
    if (name === 'points_per_dollar' && value === null) return;
    const current = organization?.[name] ?? (NUMBER_FIELDS.has(name) ? null : '');
    if (!organization || value !== current) payload[name] = value;
  });
  return payload;
}

function OrganizationDialog({ organization, onSaved, onCancel }) {
  const [form, setForm] = useState(() => toForm(organization));
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const editing = Boolean(organization);

  const submit = async (event) => {
    event.preventDefault();
    if (!form.name.trim()) {
      setErrors({ name: 'Enter the organization name.' });
      return;
    }
    const payload = toPayload(form, organization);
    if (editing && !Object.keys(payload).length) {
      onCancel();
      return;
    }
    setBusy(true);
    setErrors({});
    try {
      const saved = editing
        ? await api.updateAdminOrganization(organization.id, payload)
        : await api.createAdminOrganization(payload);
      onSaved(saved, editing);
    } catch (error) {
      const fieldErrors = Object.fromEntries(
        FIELDS.map(({ name }) => [name, firstError(error, name)]).filter(([, value]) => value),
      );
      setErrors(
        Object.keys(fieldErrors).length
          ? fieldErrors
          : {
              detail:
                firstError(error, 'non_field_errors') ||
                error.message ||
                'The organization could not be saved.',
            },
      );
      setBusy(false);
    }
  };

  return (
    <Modal
      title={editing ? `Edit ${organization.name}` : 'Add an organization'}
      onClose={busy ? undefined : onCancel}
      actions={
        <>
          <button className="button" type="button" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
          <button
            className="button button-primary"
            type="submit"
            form="organization-dialog-form"
            disabled={busy}
          >
            {busy ? 'Saving…' : editing ? 'Save changes' : 'Add organization'}
          </button>
        </>
      }
    >
      <form
        id="organization-dialog-form"
        className="organizations-form"
        onSubmit={submit}
        noValidate
      >
        {errors.detail && (
          <p className="banner banner-error" role="alert">
            {errors.detail}
          </p>
        )}
        {FIELDS.map(({ name, label, type, maxLength, hint }, index) => (
          <div className="organizations-field" key={name}>
            <label htmlFor={`organization-${name}`}>{label}</label>
            <input
              id={`organization-${name}`}
              type={type}
              inputMode={type === 'number' ? 'numeric' : undefined}
              min={type === 'number' ? 1 : undefined}
              maxLength={maxLength}
              value={form[name]}
              disabled={busy}
              aria-invalid={Boolean(errors[name])}
              aria-describedby={`organization-${name}-hint`}
              onChange={(event) => {
                const { value } = event.target;
                setForm((current) => ({ ...current, [name]: value }));
                setErrors((current) => ({ ...current, [name]: undefined }));
              }}
              data-autofocus={index === 0 ? true : undefined}
            />
            <small id={`organization-${name}-hint`} className={errors[name] ? 'error' : ''}>
              {errors[name] || hint}
            </small>
          </div>
        ))}
      </form>
    </Modal>
  );
}

function DeactivateDialog({ organization, busy, error, onConfirm, onCancel }) {
  return (
    <Modal
      title={`Deactivate ${organization.name}?`}
      onClose={busy ? undefined : onCancel}
      actions={
        <>
          <button
            className="button"
            type="button"
            onClick={onCancel}
            disabled={busy}
            data-autofocus
          >
            Cancel
          </button>
          <button
            className="button button-danger"
            type="button"
            onClick={onConfirm}
            disabled={busy}
          >
            {busy ? 'Deactivating…' : 'Deactivate'}
          </button>
        </>
      }
    >
      <ul className="organizations-effects">
        <li>Its sponsor users can no longer sign in.</li>
        <li>Its drivers lose its catalog, cart and points until it is reactivated.</li>
        <li>New drivers can no longer apply to it.</li>
      </ul>
      <p>Nothing is deleted. You can reactivate it at any time.</p>
      {error && (
        <p className="banner banner-error" role="alert">
          {error}
        </p>
      )}
    </Modal>
  );
}

/** Create, edit, deactivate and reactivate sponsor organizations. */
export default function OrganizationsPanel() {
  const request = useApiRequest(useCallback(() => api.getAdminOrganizationDetails(), []));
  const { data: organizations, setData } = request;
  const [editing, setEditing] = useState(null);
  const [deactivating, setDeactivating] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [notice, setNotice] = useState('');
  const [failure, setFailure] = useState('');

  const replace = (saved) =>
    setData((current) => {
      const rows = current || [];
      const exists = rows.some((row) => row.id === saved.id);
      const next = exists
        ? rows.map((row) => (row.id === saved.id ? saved : row))
        : [...rows, saved];
      return next.sort((a, b) => a.name.localeCompare(b.name));
    });

  const setActive = async (organization, isActive) => {
    setBusyId(organization.id);
    setFailure('');
    setNotice('');
    try {
      const saved = await api.updateAdminOrganization(organization.id, { is_active: isActive });
      replace(saved);
      setDeactivating(null);
      setNotice(`${saved.name} is ${saved.is_active ? 'active again' : 'deactivated'}.`);
    } catch (error) {
      setFailure(error.message || 'The organization could not be changed.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="card users-settings-card" aria-labelledby="organizations-heading">
      <div className="organizations-heading">
        <div>
          <h2 id="organizations-heading">Sponsor organizations</h2>
          <p className="users-settings-hint">
            Add organizations, change their settings, or deactivate one that has left the program.
          </p>
        </div>
        {organizations && (
          <button
            className="button button-primary"
            type="button"
            onClick={() => {
              setNotice('');
              setEditing('new');
            }}
          >
            Add organization
          </button>
        )}
      </div>
      {notice && (
        <p className="banner banner-success" role="status">
          {notice}
        </p>
      )}
      {failure && !deactivating && (
        <p className="banner banner-error" role="alert">
          {failure}
        </p>
      )}
      {request.error && !organizations ? (
        <div className="banner banner-error" role="alert">
          Organizations couldn&apos;t be loaded.{' '}
          <button className="button" type="button" onClick={request.reload}>
            Try again
          </button>
        </div>
      ) : !organizations ? (
        <p>Loading organizations…</p>
      ) : organizations.length === 0 ? (
        <p>No organizations yet.</p>
      ) : (
        <ul className="organizations-list">
          {organizations.map((organization) => (
            <li key={organization.id}>
              <div>
                <strong>{organization.name}</strong>
                <small>
                  {organization.sponsor_count} sponsor user
                  {organization.sponsor_count === 1 ? '' : 's'} · {organization.driver_count}{' '}
                  approved driver{organization.driver_count === 1 ? '' : 's'} ·{' '}
                  {organization.points_per_dollar.toLocaleString()} points per dollar
                </small>
              </div>
              <span
                className={`badge badge-dot ${organization.is_active ? 'badge-success' : 'badge-neutral'}`}
              >
                {organization.is_active ? 'Active' : 'Inactive'}
              </span>
              <span className="organizations-actions">
                <button
                  className="button"
                  type="button"
                  aria-label={`Edit ${organization.name}`}
                  onClick={() => {
                    setNotice('');
                    setEditing(organization);
                  }}
                >
                  Edit
                </button>
                {organization.is_active ? (
                  <button
                    className="button button-danger-outline"
                    type="button"
                    aria-label={`Deactivate ${organization.name}`}
                    onClick={() => {
                      setFailure('');
                      setDeactivating(organization);
                    }}
                  >
                    Deactivate
                  </button>
                ) : (
                  <button
                    className="button"
                    type="button"
                    disabled={busyId === organization.id}
                    aria-label={`Reactivate ${organization.name}`}
                    onClick={() => setActive(organization, true)}
                  >
                    {busyId === organization.id ? 'Reactivating…' : 'Reactivate'}
                  </button>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {editing && (
        <OrganizationDialog
          organization={editing === 'new' ? null : editing}
          onSaved={(saved, wasEditing) => {
            replace(saved);
            setEditing(null);
            setNotice(wasEditing ? `Saved ${saved.name}.` : `Added ${saved.name}.`);
          }}
          onCancel={() => setEditing(null)}
        />
      )}
      {deactivating && (
        <DeactivateDialog
          organization={deactivating}
          busy={busyId === deactivating.id}
          error={failure}
          onConfirm={() => setActive(deactivating, false)}
          onCancel={() => setDeactivating(null)}
        />
      )}
    </section>
  );
}
