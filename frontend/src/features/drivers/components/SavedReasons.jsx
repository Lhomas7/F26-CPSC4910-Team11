import { useCallback } from 'react';

import { getBehaviors } from 'api';
import useApiRequest from 'hooks/useApiRequest';

/**
 * The organization's saved point behaviors (managed on the Points page) as
 * one-click reasons. Awards offer the behaviors that earn points, deductions
 * the ones that cost points. Picking one fills in its reason and points.
 * Shows nothing while loading, on failure, or when none are saved.
 */
export default function SavedReasons({ mode, onPick, disabled = false }) {
  const { data } = useApiRequest(useCallback(() => getBehaviors(), []));
  const kind = mode === 'deduct' ? 'bad' : 'good';
  const rows = Array.isArray(data) ? data.filter((behavior) => behavior.kind === kind) : [];
  if (!rows.length) return null;

  return (
    <div className="saved-reasons" role="group" aria-label="Saved reasons">
      <span className="saved-reasons-label">Saved reasons</span>
      <div className="saved-reasons-list">
        {rows.map((behavior) => (
          <button
            key={behavior.id}
            className="chip"
            type="button"
            disabled={disabled}
            aria-label={`Use “${behavior.description}” (${behavior.point_value.toLocaleString()} points)`}
            onClick={() => onPick({ reason: behavior.description, points: behavior.point_value })}
          >
            <span className="chip-content">
              <span>{behavior.description}</span>
              <span className="chip-count">
                {mode === 'deduct' ? '−' : '+'}
                {behavior.point_value.toLocaleString()}
              </span>
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}
