import { useCallback, useMemo, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';

import { getDrivers } from 'api';
import PageHeader from 'app/PageHeader';
import { useAuth } from 'auth/AuthContext';
import Skeleton from 'components/feedback/Skeleton';
import StatePanel from 'components/feedback/StatePanel';
import Avatar from 'components/primitives/Avatar';
import { SearchIcon } from 'components/primitives/Icons';
import useApiRequest from 'hooks/useApiRequest';
import { DriverMfaRequirement } from 'features/sponsors';
import BulkPointsDialog from '../components/BulkPointsDialog';
import LinkDriverForm from '../components/LinkDriverForm';
import '../Drivers.css';

const FILTERS = [
  ['all', 'Total drivers', 'Show all drivers'],
  ['approved', 'Approved', 'Show approved only'],
  ['pending', 'Pending', 'Show pending only'],
];

const SORTS = {
  name: ['Name (A–Z)', (a, b) => a.name.localeCompare(b.name)],
  'points-desc': [
    'Points (high to low)',
    (a, b) => Number(b.point_balance || 0) - Number(a.point_balance || 0),
  ],
  'points-asc': [
    'Points (low to high)',
    (a, b) => Number(a.point_balance || 0) - Number(b.point_balance || 0),
  ],
};

export default function DriverListPage() {
  const { user } = useAuth();
  const routeNotice = useLocation().state?.notice;
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [sort, setSort] = useState('name');
  const [notice, setNotice] = useState(routeNotice || '');
  const [selectedIds, setSelectedIds] = useState(() => new Set());
  const [adjusting, setAdjusting] = useState(false);

  const {
    data: drivers,
    status,
    error,
    reload: loadDrivers,
  } = useApiRequest(useCallback(() => getDrivers(), []));

  const counts = useMemo(
    () =>
      (drivers || []).reduce(
        (result, driver) => ({
          ...result,
          total: result.total + 1,
          [driver.status]: (result[driver.status] || 0) + 1,
          points: result.points + Number(driver.point_balance || 0),
        }),
        { total: 0, approved: 0, pending: 0, points: 0 },
      ),
    [drivers],
  );

  const visibleDrivers = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    const [, compare] = SORTS[sort];
    return (
      (drivers || [])
        .filter(
          (driver) =>
            (statusFilter === 'all' || driver.status === statusFilter) &&
            (!query ||
              driver.name.toLocaleLowerCase().includes(query) ||
              driver.username?.toLocaleLowerCase().includes(query)),
        )
        // Ties fall back to name so the order never jumps around.
        .sort((a, b) => compare(a, b) || a.name.localeCompare(b.name))
    );
  }, [drivers, search, statusFilter, sort]);

  // Only approved drivers can have points changed, so only they can be selected.
  const visibleApproved = visibleDrivers.filter((driver) => driver.status === 'approved');
  const selectedDrivers = (drivers || []).filter(
    (driver) => driver.status === 'approved' && selectedIds.has(driver.id),
  );
  const allVisibleSelected =
    visibleApproved.length > 0 && visibleApproved.every((driver) => selectedIds.has(driver.id));

  const toggle = (driverId) =>
    setSelectedIds((current) => {
      const next = new Set(current);
      if (next.has(driverId)) next.delete(driverId);
      else next.add(driverId);
      return next;
    });

  const toggleAllVisible = () =>
    setSelectedIds((current) => {
      const next = new Set(current);
      visibleApproved.forEach((driver) =>
        allVisibleSelected ? next.delete(driver.id) : next.add(driver.id),
      );
      return next;
    });

  const onBulkAdjusted = async (result, pointChange) => {
    setAdjusting(false);
    setSelectedIds(new Set());
    const amount = Math.abs(pointChange).toLocaleString();
    const noun = result.adjusted === 1 ? 'driver' : 'drivers';
    setNotice(
      pointChange > 0
        ? `Awarded ${amount} points to ${result.adjusted} ${noun}.`
        : `Deducted ${amount} points from ${result.adjusted} ${noun}.`,
    );
    await loadDrivers();
  };

  const clearFilters = () => {
    setSearch('');
    setStatusFilter('all');
  };

  const handleLinked = async (driver) => {
    await loadDrivers();
    setNotice(
      `@${driver.username} was invited to ${user.company || 'your organization'} and is waiting for approval.`,
    );
  };

  if (status !== 'loading' && status !== 'ready')
    return (
      <div className="drivers-page">
        <PageHeader title="Drivers" subtitle="Manage enrollment, balances, and driver access" />
        <main className="drivers-content">
          <StatePanel tone="error" title="Drivers couldn't be loaded">
            <p>{error.message}</p>
            <button className="button button-primary" type="button" onClick={loadDrivers}>
              Try again
            </button>
          </StatePanel>
        </main>
      </div>
    );

  if (!drivers)
    return (
      <div className="drivers-page">
        <PageHeader title="Drivers" subtitle="Manage enrollment, balances, and driver access" />
        <main className="drivers-content" aria-label="Loading drivers">
          <div className="drivers-summary" aria-hidden="true">
            {[0, 1, 2, 3].map((item) => (
              <Skeleton key={item} className="drivers-skeleton drivers-skeleton-summary" />
            ))}
          </div>
          <Skeleton className="drivers-skeleton drivers-skeleton-list" />
        </main>
      </div>
    );

  const hasFilters = Boolean(search.trim()) || statusFilter !== 'all';

  return (
    <div className="drivers-page">
      <PageHeader title="Drivers" subtitle="Manage enrollment, balances, and driver access" />
      <main className="drivers-content">
        {notice && (
          <div className="banner banner-success drivers-notice" role="status">
            <span>{notice}</span>
            <button type="button" aria-label="Dismiss notice" onClick={() => setNotice('')}>
              ×
            </button>
          </div>
        )}

        {drivers.length > 0 && (
          <section className="drivers-summary" aria-label="Driver overview">
            {FILTERS.map(([value, label, hint]) => (
              <button
                key={value}
                type="button"
                className={`stat${value === 'pending' ? ' stat-warning' : ''}`}
                aria-pressed={statusFilter === value}
                onClick={() => setStatusFilter(value)}
              >
                <span className="stat-label">{label}</span>
                <strong className="stat-value">{counts[value === 'all' ? 'total' : value]}</strong>
                <small className="stat-note">{hint}</small>
              </button>
            ))}
            <div className="stat">
              <span className="stat-label">Total points</span>
              <strong className="stat-value">{counts.points.toLocaleString()}</strong>
              <small className="stat-note">Held by your drivers</small>
            </div>
          </section>
        )}

        <section className="drivers-directory" aria-labelledby="drivers-directory-heading">
          <div className="drivers-directory-heading">
            <div>
              <h2 id="drivers-directory-heading">Driver directory</h2>
              <p>Select a driver to review enrollment, adjust points, or see their history.</p>
            </div>
          </div>

          {drivers.length > 0 && (
            <>
              <div className="drivers-toolbar">
                <label className="drivers-search" htmlFor="driver-search">
                  <SearchIcon className="drivers-search-icon" size={15} />
                  <span className="sr-only">Search drivers</span>
                  <input
                    id="driver-search"
                    type="search"
                    aria-label="Search drivers"
                    placeholder="Search by driver name or username"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                  />
                </label>
                <div
                  className="drivers-filters"
                  role="group"
                  aria-label="Filter by enrollment status"
                >
                  {[
                    ['all', 'All', counts.total],
                    ['approved', 'Approved', counts.approved],
                    ['pending', 'Pending', counts.pending],
                  ].map(([value, label, count]) => (
                    <button
                      key={value}
                      className="chip"
                      type="button"
                      aria-pressed={statusFilter === value}
                      onClick={() => setStatusFilter(value)}
                    >
                      <span className="chip-content">
                        <span>{label}</span>
                        <span className="chip-count">{count}</span>
                      </span>
                    </button>
                  ))}
                </div>
                <label className="drivers-sort" htmlFor="driver-sort">
                  <span>Sort</span>
                  <select
                    id="driver-sort"
                    value={sort}
                    onChange={(event) => setSort(event.target.value)}
                  >
                    {Object.entries(SORTS).map(([value, [label]]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                <LinkDriverForm
                  company={user.company}
                  onLinked={handleLinked}
                  triggerClassName="drivers-toolbar-action"
                />
              </div>
              <div className="drivers-bulk-bar">
                <p className="drivers-count" aria-live="polite">
                  {hasFilters
                    ? `Showing ${visibleDrivers.length} of ${drivers.length} drivers`
                    : `${drivers.length} drivers`}
                  {selectedDrivers.length > 0 && ` · ${selectedDrivers.length} selected`}
                </p>
                {visibleApproved.length > 0 && (
                  <div className="drivers-bulk-actions">
                    <button className="button" type="button" onClick={toggleAllVisible}>
                      {allVisibleSelected ? 'Clear selection' : 'Select all approved'}
                    </button>
                    <button
                      className="button button-primary"
                      type="button"
                      disabled={selectedDrivers.length === 0}
                      onClick={() => setAdjusting(true)}
                    >
                      Adjust points for selected
                    </button>
                  </div>
                )}
              </div>
            </>
          )}

          {drivers.length === 0 ? (
            <StatePanel title="No drivers linked yet">
              <p>
                Add an existing driver account to your organization by username. Once linked, you
                can approve their enrollment and start awarding points.
              </p>
              <LinkDriverForm company={user.company} onLinked={handleLinked} />
            </StatePanel>
          ) : visibleDrivers.length === 0 ? (
            <StatePanel
              title={
                search.trim()
                  ? `No drivers match “${search.trim()}”`
                  : `No ${statusFilter} drivers yet`
              }
            >
              <p>
                Try a different name or username, or clear the search and filters to see everyone.
              </p>
              <button className="button" type="button" onClick={clearFilters}>
                Clear search and filters
              </button>
            </StatePanel>
          ) : (
            <div className="driver-card-grid">
              {visibleDrivers.map((driver) => (
                <article className={`card driver-card ${driver.status}`} key={driver.id}>
                  {driver.status === 'approved' && (
                    <label className="driver-card-select">
                      <input
                        type="checkbox"
                        checked={selectedIds.has(driver.id)}
                        onChange={() => toggle(driver.id)}
                      />
                      <span className="sr-only">Select {driver.name}</span>
                    </label>
                  )}
                  <div className="driver-card-person">
                    <Avatar className="driver-card-avatar" name={driver.name} />
                    <div>
                      <h3>
                        <Link to={`/drivers/${driver.id}`} aria-label={`View ${driver.name}`}>
                          {driver.name}
                        </Link>
                      </h3>
                      <p className="driver-card-username">@{driver.username}</p>
                      <span
                        className={`badge badge-dot ${driver.status === 'approved' ? 'badge-success' : 'badge-warning'}`}
                      >
                        {driver.status === 'approved' ? 'Approved' : 'Pending approval'}
                      </span>
                    </div>
                  </div>
                  <ul className="driver-card-contact" aria-label={`Contact ${driver.name}`}>
                    {driver.email && (
                      <li>
                        <a href={`mailto:${driver.email}`}>{driver.email}</a>
                      </li>
                    )}
                    {driver.phone_number && (
                      <li>
                        <a href={`tel:${driver.phone_number}`}>{driver.phone_number}</a>
                      </li>
                    )}
                    {!driver.email && !driver.phone_number && (
                      <li className="is-empty">No contact info</li>
                    )}
                  </ul>
                  <div className="driver-card-balance">
                    <span>Point balance</span>
                    <strong>
                      {Number(driver.point_balance || 0).toLocaleString()} <small>pts</small>
                    </strong>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>

        <DriverMfaRequirement company={user.company} />
      </main>
      {adjusting && (
        <BulkPointsDialog
          drivers={selectedDrivers}
          limits={selectedDrivers[0]?.point_limits}
          onDone={onBulkAdjusted}
          onCancel={() => setAdjusting(false)}
        />
      )}
    </div>
  );
}
