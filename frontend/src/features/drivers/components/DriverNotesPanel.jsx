import { useCallback, useState } from 'react';

import { addDriverNote, deleteDriverNote, getDriverNotes } from 'api';
import { useAuth } from 'auth/AuthContext';
import ConfirmDialog from 'components/feedback/ConfirmDialog';
import useApiRequest from 'hooks/useApiRequest';

const MAX_NOTE_LENGTH = 2000;
const noteDateFormat = new Intl.DateTimeFormat('en-US', {
  dateStyle: 'medium',
  timeStyle: 'short',
});

/** Internal notes shared by the sponsor users at this organization. Drivers never see them. */
export default function DriverNotesPanel({ driverId, driverName }) {
  const { user } = useAuth();
  const viewingAs = Boolean(user?.impersonation?.active);
  const {
    data: notes,
    setData: setNotes,
    status,
    error: loadError,
    reload,
  } = useApiRequest(useCallback(() => getDriverNotes(driverId), [driverId]));
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [deleting, setDeleting] = useState(null);

  const submit = async (event) => {
    event.preventDefault();
    if (!draft.trim()) {
      setError('Write a note before saving.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const note = await addDriverNote(driverId, draft);
      setNotes((current) => [note, ...(current || [])]);
      setDraft('');
    } catch (requestError) {
      const fieldError = requestError.data?.body;
      setError(Array.isArray(fieldError) ? fieldError.join(' ') : requestError.message);
    } finally {
      setBusy(false);
    }
  };

  const confirmDelete = async () => {
    setBusy(true);
    setError('');
    try {
      await deleteDriverNote(driverId, deleting.id);
      setNotes((current) => current.filter((note) => note.id !== deleting.id));
    } catch (requestError) {
      setError(requestError.message || 'The note could not be deleted.');
    } finally {
      setDeleting(null);
      setBusy(false);
    }
  };

  return (
    <section className="card driver-notes" aria-labelledby="driver-notes-heading">
      <header>
        <h2 id="driver-notes-heading">Internal notes</h2>
        <p>
          Shared with the other sponsor users at your organization. {driverName} never sees these.
        </p>
      </header>
      <div className="driver-notes-body">
        {!viewingAs && (
          <form className="driver-notes-form" onSubmit={submit} noValidate>
            <label htmlFor="driver-note-body">Add a note</label>
            <textarea
              id="driver-note-body"
              value={draft}
              maxLength={MAX_NOTE_LENGTH}
              rows={3}
              onChange={(event) => {
                setDraft(event.target.value);
                setError('');
              }}
              aria-invalid={Boolean(error)}
              aria-describedby="driver-note-hint"
              disabled={busy}
            />
            <div className="driver-notes-form-footer">
              <small
                id="driver-note-hint"
                className={error ? 'error' : ''}
                role={error ? 'alert' : undefined}
              >
                {error || `${draft.length}/${MAX_NOTE_LENGTH}`}
              </small>
              <button className="button button-primary" type="submit" disabled={busy}>
                {busy && !deleting ? 'Saving…' : 'Save note'}
              </button>
            </div>
          </form>
        )}
        {status === 'error' || status === 'forbidden' || status === 'not-found' ? (
          <div className="driver-history-error" role="alert">
            <strong>Notes couldn&apos;t be loaded</strong>
            <p>{loadError.message}</p>
            <button className="button" type="button" onClick={reload}>
              Try again
            </button>
          </div>
        ) : !notes ? (
          <p className="point-history-empty" role="status">
            Loading notes…
          </p>
        ) : notes.length === 0 ? (
          <p className="point-history-empty">No notes about {driverName} yet.</p>
        ) : (
          <ol className="driver-notes-list" aria-label={`Notes about ${driverName}`}>
            {notes.map((note) => (
              <li key={note.id}>
                <p className="driver-note-text">{note.body}</p>
                <div className="driver-note-meta">
                  <span>
                    {note.author_name} ·{' '}
                    <time dateTime={note.created_at}>
                      {noteDateFormat.format(new Date(note.created_at))}
                    </time>
                  </span>
                  {note.is_author && !viewingAs && (
                    <button
                      className="button driver-note-delete"
                      type="button"
                      onClick={() => setDeleting(note)}
                      disabled={busy}
                      aria-label={`Delete note from ${noteDateFormat.format(new Date(note.created_at))}`}
                    >
                      Delete
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>
      {deleting && (
        <ConfirmDialog
          title="Delete this note?"
          message="Your colleagues will no longer see it. This can't be undone."
          confirmLabel="Delete note"
          busy={busy}
          onConfirm={confirmDelete}
          onCancel={() => setDeleting(null)}
        />
      )}
    </section>
  );
}
