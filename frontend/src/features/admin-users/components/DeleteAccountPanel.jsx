import { useState } from 'react';

import ConfirmPasswordDialog from 'components/feedback/ConfirmPasswordDialog';

/**
 * Permanently delete an account. `onDelete(password)` sends the request; if it
 * rejects, the password dialog stays open and shows the error.
 */
export default function DeleteAccountPanel({ name, onDelete }) {
  const [confirming, setConfirming] = useState(false);

  return (
    <section className="card delete-account-panel" aria-labelledby="delete-account-heading">
      <h2 id="delete-account-heading">Delete account</h2>
      <p>
        Permanently remove {name} and their history, including points and purchases. This can&apos;t
        be undone. To only block sign-in, make the account inactive instead.
      </p>
      <button className="button button-danger" type="button" onClick={() => setConfirming(true)}>
        Delete account
      </button>
      {confirming && (
        <ConfirmPasswordDialog
          title="Delete this account permanently?"
          message={`${name} and all of their history will be deleted. This can't be undone. Enter your password to confirm.`}
          confirmLabel="Delete account"
          onConfirm={onDelete}
          onCancel={() => setConfirming(false)}
        />
      )}
    </section>
  );
}
