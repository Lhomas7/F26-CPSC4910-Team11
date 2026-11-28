import { Link } from 'react-router-dom';

export default function QuickActions({ children, subtitle = 'Where to go next.' }) {
  return (
    <section className="card home-quick-actions" aria-labelledby="home-actions-heading">
      <h3 id="home-actions-heading">Quick actions</h3>
      <p>{subtitle}</p>
      <div className="home-quick-actions-row">{children}</div>
    </section>
  );
}

/**
 * A large, labeled destination for the quick actions grid: an icon, the page
 * name, and a short line about what is there. The whole tile is the link.
 */
export function QuickActionTile({ to, icon: Icon, label, description }) {
  return (
    <Link className="home-action-tile" to={to}>
      <span className="home-action-tile-icon" aria-hidden="true">
        <Icon size={20} />
      </span>
      <span className="home-action-tile-text">
        <strong>{label}</strong>
        <small>{description}</small>
      </span>
    </Link>
  );
}
