import { NavLink } from 'react-router-dom';

const TABS = {
  admin: [
    { to: '/reports', label: 'Sales', end: true },
    { to: '/reports/invoices', label: 'Invoices' },
    { to: '/reports/audit', label: 'Audit log' },
  ],
  sponsor: [
    { to: '/reports', label: 'Point tracking', end: true },
    { to: '/reports/audit', label: 'Audit log' },
  ],
};

/** Links between the reports available to this role. */
export default function ReportTabs({ role }) {
  const tabs = TABS[role] || [];
  if (tabs.length < 2) return null;
  return (
    <nav className="reports-tabs" aria-label="Reports">
      {tabs.map((tab) => (
        <NavLink
          key={tab.to}
          to={tab.to}
          end={tab.end}
          className={({ isActive }) => `button${isActive ? ' button-primary' : ''}`}
        >
          {tab.label}
        </NavLink>
      ))}
    </nav>
  );
}
