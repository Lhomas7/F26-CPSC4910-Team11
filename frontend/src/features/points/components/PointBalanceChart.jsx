import '../Points.css';

const WIDTH = 640;
const HEIGHT = 220;
const PAD = { top: 16, right: 16, bottom: 32, left: 56 };

const dateFormat = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric' });
const fullDateFormat = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
});

/** Round up to a tidy axis maximum (1, 2, 2.5 or 5 times a power of ten). */
function niceMax(value) {
  if (value <= 0) return 10;
  const magnitude = 10 ** Math.floor(Math.log10(value));
  const step = [1, 2, 2.5, 5, 10].find((factor) => factor * magnitude >= value);
  return step * magnitude;
}

/**
 * A step chart of a driver's balance after each point change, oldest first.
 * `points` come from the sponsor points-timeline endpoint. A visually hidden
 * table repeats the data for screen readers.
 */
export default function PointBalanceChart({ points, driverName }) {
  if (!points.length) {
    return <p className="point-history-empty">No point changes for {driverName} yet.</p>;
  }

  const times = points.map((point) => new Date(point.changed_at).getTime());
  const start = times[0];
  const end = times[times.length - 1];
  const span = end - start || 1;
  const maxBalance = niceMax(Math.max(...points.map((point) => point.balance)));
  const plotWidth = WIDTH - PAD.left - PAD.right;
  const plotHeight = HEIGHT - PAD.top - PAD.bottom;

  const x = (time) =>
    points.length === 1 ? PAD.left + plotWidth / 2 : PAD.left + ((time - start) / span) * plotWidth;
  const y = (balance) => PAD.top + plotHeight - (balance / maxBalance) * plotHeight;

  // Each change holds its balance until the next one: a step line.
  let path = `M ${x(times[0])} ${y(0)}`;
  points.forEach((point, index) => {
    path += ` V ${y(point.balance)}`;
    if (index < points.length - 1) path += ` H ${x(times[index + 1])}`;
  });

  const ticks = [0, maxBalance / 2, maxBalance];
  const last = points[points.length - 1];
  const summary = `${driverName}'s point balance over ${points.length} change${points.length === 1 ? '' : 's'}, from ${fullDateFormat.format(start)} to ${fullDateFormat.format(end)}. Current balance ${last.balance.toLocaleString()} points; highest ${Math.max(...points.map((p) => p.balance)).toLocaleString()} points.`;

  return (
    <figure className="point-balance-chart">
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={summary}>
        {ticks.map((tick) => (
          <g key={tick} className="point-balance-chart-grid">
            <line x1={PAD.left} x2={WIDTH - PAD.right} y1={y(tick)} y2={y(tick)} />
            <text x={PAD.left - 8} y={y(tick)} dy="0.32em" textAnchor="end">
              {tick.toLocaleString()}
            </text>
          </g>
        ))}
        <path className="point-balance-chart-line" d={path} />
        {points.map((point, index) => (
          <circle
            key={`${point.changed_at}-${index}`}
            className={`point-balance-chart-dot${point.point_change < 0 ? ' is-deduction' : ''}`}
            cx={x(times[index])}
            cy={y(point.balance)}
            r="3.5"
          >
            <title>
              {`${fullDateFormat.format(times[index])}: ${point.point_change > 0 ? '+' : '−'}${Math.abs(point.point_change).toLocaleString()} → ${point.balance.toLocaleString()} pts`}
            </title>
          </circle>
        ))}
        <g className="point-balance-chart-axis">
          <text x={PAD.left} y={HEIGHT - 8} textAnchor="start">
            {dateFormat.format(start)}
          </text>
          {points.length > 1 && (
            <text x={WIDTH - PAD.right} y={HEIGHT - 8} textAnchor="end">
              {dateFormat.format(end)}
            </text>
          )}
        </g>
      </svg>
      <table className="sr-only">
        <caption>Point balance after each change</caption>
        <thead>
          <tr>
            <th scope="col">Date</th>
            <th scope="col">Change</th>
            <th scope="col">Balance</th>
          </tr>
        </thead>
        <tbody>
          {points.map((point, index) => (
            <tr key={`${point.changed_at}-${index}`}>
              <td>{fullDateFormat.format(times[index])}</td>
              <td>{point.point_change.toLocaleString()}</td>
              <td>{point.balance.toLocaleString()}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
