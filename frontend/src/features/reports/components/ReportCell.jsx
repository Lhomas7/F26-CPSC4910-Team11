/** A table cell that carries its column label, shown when the table stacks on narrow screens. */
export default function ReportCell({ label, children }) {
  return (
    <td role="cell">
      <span className="reports-cell-label" aria-hidden="true">
        {label}
      </span>
      <span className="reports-cell-value">{children}</span>
    </td>
  );
}
