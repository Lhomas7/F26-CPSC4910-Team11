import { useState } from 'react';

import { deleteProduct } from 'api/catalog';
import ConfirmDialog from 'components/feedback/ConfirmDialog';

/** Delete a product after confirming. Purchase history keeps its own copy of it. */
export default function DeleteProductControl({ product, disabled, onDeleted }) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const confirm = async () => {
    setBusy(true);
    setError('');
    try {
      await deleteProduct(product.id);
      setConfirming(false);
      onDeleted(product);
    } catch (failure) {
      setConfirming(false);
      setError(failure.message || 'The product could not be deleted.');
      setBusy(false);
    }
  };

  return (
    <div className="catalog-provider-refresh">
      <button
        className="button button-danger-outline"
        type="button"
        disabled={disabled || busy}
        onClick={() => {
          setError('');
          setConfirming(true);
        }}
        aria-label={`Delete ${product.name}`}
      >
        {busy ? 'Deleting…' : 'Delete'}
      </button>
      {error && <small role="alert">{error}</small>}
      {confirming && (
        <ConfirmDialog
          title={`Delete ${product.name}?`}
          message="Drivers will no longer see or buy it, and it is removed from their carts. Past purchases of it stay in purchase history. This can't be undone."
          confirmLabel="Delete product"
          busy={busy}
          onConfirm={confirm}
          onCancel={() => setConfirming(false)}
        />
      )}
    </div>
  );
}
