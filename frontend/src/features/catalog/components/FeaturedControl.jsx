import { useState } from 'react';

import { setProductFeatured } from 'api/catalog';

/** Sponsor button that adds a product to, or removes it from, the featured section. */
export default function FeaturedControl({ product, disabled, onSaved, onAccessError }) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const action = product.is_featured ? 'Remove from featured' : 'Feature product';

  const save = async () => {
    if (saving || disabled) return;
    setSaving(true);
    setError('');
    try {
      onSaved(await setProductFeatured(product.id, !product.is_featured));
    } catch (requestError) {
      if ([401, 403, 409].includes(requestError.status)) {
        onAccessError(requestError);
      } else {
        const fieldError = requestError.data?.is_featured;
        setError(
          (Array.isArray(fieldError) ? fieldError.join(' ') : fieldError) ||
            requestError.message ||
            'Try again in a moment.',
        );
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      {error && (
        <div className="banner banner-error catalog-product-error" role="alert">
          <strong>Couldn&apos;t update the featured section.</strong>
          <p>{error}</p>
        </div>
      )}
      <button
        className="button"
        type="button"
        disabled={disabled || saving}
        aria-pressed={product.is_featured}
        aria-label={
          saving ? `Saving featured status for ${product.name}` : `${action}: ${product.name}`
        }
        onClick={save}
      >
        {saving ? 'Saving…' : action}
      </button>
    </>
  );
}
