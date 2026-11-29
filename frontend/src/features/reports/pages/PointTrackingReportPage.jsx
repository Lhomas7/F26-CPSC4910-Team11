import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import * as api from 'api';
import PageHeader from 'app/PageHeader';
import SelectMenu from 'components/forms/SelectMenu';
import StatePanel from 'components/feedback/StatePanel';
import Skeleton from 'components/feedback/Skeleton';
import useApiRequest from 'hooks/useApiRequest';
import ReportCell from '../components/ReportCell';
import ReportTabs from '../components/ReportTabs';
import { saveFile } from '../utils/format';
import './SalesReportsPage.css';
import './InvoicePage.css';

const STATUS_LABELS = {
  pending: 'Pending',
  rejected: 'Rejected',
  dropped: 'Former driver',
};

const dateFormat = new Intl.DateTimeFormat('en-US', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'UTC',
});

const points = (value) => value.toLocaleString('en-US');
const signed = (value) => (value > 0 ? `+${points(value)}` : points(value));

/** A sponsor's Driver Point Tracking report: every point change, grouped by driver. */
export default function PointTrackingReportPage() {
  const {
    data: options,
    status: optionsStatus,
    reload: reloadOptions,
  } = useApiRequest(useCallback(() => api.getPointReportOptions(), []));
  const [driverId, setDriverId] = useState('all');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [report, setReport] = useState(null);
  const [status, setStatus] = useState('idle');
  const [error, setError] = useState('');
  const [submitted, setSubmitted] = useState(null);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState('');
  const latest = useRef(0);
  const heading = useRef(null);

  useEffect(() => {
    document.title = 'Driver point tracking | Good Driver Incentive Program';
  }, []);

  const driverOptions = useMemo(
    () => [
      { value: 'all', label: 'All drivers' },
      ...(options?.drivers || []).map((driver) => ({
        value: String(driver.id),
        label: driver.name,
        searchText: `${driver.name} ${driver.username}`,
        meta: [`@${driver.username}`, STATUS_LABELS[driver.status]].filter(Boolean).join(' · '),
      })),
    ],
    [options?.drivers],
  );
  const dateError =
    startDate && endDate && startDate > endDate
      ? 'Choose an end date on or after the start date.'
      : '';

  const run = async () => {
    if (dateError) return;
    const scope = { driverId, startDate, endDate };
    const requestId = ++latest.current;
    setStatus('loading');
    setError('');
    setDownloadError('');
    try {
      const result = await api.getPointReport(scope);
      if (requestId !== latest.current) return;
      setReport(result);
      setSubmitted(scope);
      setStatus('ready');
      window.setTimeout(() => heading.current?.focus(), 0);
    } catch (failure) {
      if (requestId !== latest.current) return;
      setError(failure.message || 'The report could not be loaded.');
      setStatus('error');
    }
  };

  const download = async () => {
    if (!submitted || downloading) return;
    setDownloading(true);
    setDownloadError('');
    try {
      const { blob, filename } = await api.downloadPointReport(submitted);
      saveFile(blob, filename);
    } catch (failure) {
      setDownloadError(failure.message || 'The report could not be downloaded. Try again.');
    } finally {
      setDownloading(false);
    }
  };

  const changed =
    submitted &&
    (submitted.driverId !== driverId ||
      submitted.startDate !== startDate ||
      submitted.endDate !== endDate);
  const summary = report?.summary;

  return (
    <div className="reports-page">
      <PageHeader
        title="Driver point tracking"
        subtitle="Every point change for your drivers, with who made it and why"
        actions={<ReportTabs role="sponsor" />}
      />
      <main className="reports-content">
        <p className="sr-only" role="status" aria-live="polite">
          {status === 'loading'
            ? 'Loading point tracking report'
            : status === 'ready'
              ? `Report ready. ${report?.drivers.length || 0} drivers.`
              : error}
        </p>
        {optionsStatus === 'loading' && !options && (
          <Skeleton className="reports-controls-skeleton" aria-label="Loading drivers" />
        )}
        {optionsStatus === 'error' && !options && (
          <StatePanel tone="error" title="Drivers couldn't be loaded">
            <p>Check the server connection and try again.</p>
            <button className="button button-primary" type="button" onClick={reloadOptions}>
              Try again
            </button>
          </StatePanel>
        )}
        {options && (
          <section className="card reports-controls" aria-labelledby="points-scope-heading">
            <div>
              <h2 id="points-scope-heading">Report scope</h2>
              <p>
                Choose all drivers or one driver, and an optional date range. Totals are each
                driver&apos;s current balance with your organization.
              </p>
            </div>
            <div className="reports-filter-grid">
              <label>
                <span>Driver</span>
                <SelectMenu
                  label="Driver"
                  value={driverId}
                  options={driverOptions}
                  onChange={setDriverId}
                  searchable
                />
              </label>
              <label>
                <span>From</span>
                <input
                  className="reports-date"
                  type="date"
                  value={startDate}
                  max={endDate || undefined}
                  onChange={(event) => setStartDate(event.target.value)}
                  aria-invalid={Boolean(dateError)}
                />
              </label>
              <label>
                <span>Through</span>
                <input
                  className="reports-date"
                  type="date"
                  value={endDate}
                  min={startDate || undefined}
                  onChange={(event) => setEndDate(event.target.value)}
                  aria-invalid={Boolean(dateError)}
                />
              </label>
              <button
                className="button button-primary reports-run"
                type="button"
                onClick={run}
                disabled={Boolean(dateError) || status === 'loading'}
              >
                {status === 'loading' ? 'Loading…' : 'Run report'}
              </button>
              {dateError && (
                <p className="reports-scope-note error" role="alert">
                  {dateError}
                </p>
              )}
            </div>
          </section>
        )}

        {status === 'idle' && options && (
          <StatePanel className="reports-state" title="Run the report">
            <p>See each driver&apos;s total points and every point change in the period.</p>
          </StatePanel>
        )}
        {status === 'loading' && <Skeleton className="reports-table-skeleton" />}
        {status === 'error' && (
          <StatePanel className="reports-state" tone="error" title="Report couldn't be loaded">
            <p>{error}</p>
            <button className="button button-primary" type="button" onClick={run}>
              Try again
            </button>
          </StatePanel>
        )}
        {report && status === 'ready' && (
          <section className="reports-results" aria-labelledby="points-heading">
            <div className="invoice-heading">
              <div>
                <h2 ref={heading} tabIndex={-1} id="points-heading">
                  Point tracking: {report.scope.sponsor_name}
                </h2>
                <p className="reports-scope">
                  {summary.driver_count.toLocaleString('en-US')}{' '}
                  {summary.driver_count === 1 ? 'driver' : 'drivers'} ·{' '}
                  {summary.change_count.toLocaleString('en-US')}{' '}
                  {summary.change_count === 1 ? 'point change' : 'point changes'}
                </p>
              </div>
              <button
                className="button"
                type="button"
                aria-disabled={downloading}
                onClick={download}
              >
                {downloading ? 'Preparing…' : 'Download CSV'}
              </button>
            </div>
            {downloadError && (
              <p className="banner banner-error" role="alert">
                {downloadError}
              </p>
            )}
            {changed && (
              <p className="banner banner-warning">
                Selections changed. Run the report again to update it.
              </p>
            )}
            <div className="reports-summary-grid" role="group" aria-label="Report summary">
              <article className="stat reports-summary">
                <span className="stat-label">Drivers</span>
                <strong className="stat-value">{points(summary.driver_count)}</strong>
                <small className="stat-note">In this report</small>
              </article>
              <article className="stat reports-summary">
                <span className="stat-label">Points added</span>
                <strong className="stat-value">{points(summary.points_added)}</strong>
                <small className="stat-note">In this period</small>
              </article>
              <article className="stat reports-summary">
                <span className="stat-label">Points removed</span>
                <strong className="stat-value">{points(summary.points_removed)}</strong>
                <small className="stat-note">Including purchases</small>
              </article>
            </div>
            {report.drivers.length === 0 ? (
              <StatePanel className="reports-state" title="No drivers in this report">
                <p>Approve a driver, or try a wider date range.</p>
              </StatePanel>
            ) : (
              report.drivers.map((group) => <DriverPoints key={group.driver.id} group={group} />)
            )}
          </section>
        )}
      </main>
    </div>
  );
}

function DriverPoints({ group }) {
  const headingId = `points-driver-${group.driver.id}`;
  const statusLabel = STATUS_LABELS[group.driver.status];
  return (
    <section className="invoice-driver" aria-labelledby={headingId}>
      <header className="invoice-driver-header">
        <h3 id={headingId}>
          {group.driver.name} <small>@{group.driver.username}</small>
          {statusLabel && <small> · {statusLabel}</small>}
        </h3>
        <p>
          Total points <strong>{points(group.total_points)}</strong> · This period{' '}
          <strong>{signed(group.period_change)}</strong>
        </p>
      </header>
      {group.changes.length === 0 ? (
        <p className="reports-scope">No point changes in this period.</p>
      ) : (
        <div className="card reports-table-card">
          <table role="table">
            <caption className="sr-only">Point changes for {group.driver.name}</caption>
            <thead>
              <tr role="row">
                {['Date (UTC)', 'Points', 'Type', 'Changed by', 'Reason'].map((column) => (
                  <th key={column} scope="col" role="columnheader">
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {group.changes.map((change) => (
                <tr role="row" key={change.id}>
                  <ReportCell label="Date (UTC)">
                    <time dateTime={change.date}>{dateFormat.format(new Date(change.date))}</time>
                  </ReportCell>
                  <ReportCell label="Points">
                    <strong
                      className={
                        change.points > 0 ? 'reports-points-positive' : 'reports-points-negative'
                      }
                    >
                      {signed(change.points)}
                    </strong>
                  </ReportCell>
                  <ReportCell label="Type">{change.type_label}</ReportCell>
                  <ReportCell label="Changed by">{change.changed_by}</ReportCell>
                  <ReportCell label="Reason">{change.reason}</ReportCell>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
