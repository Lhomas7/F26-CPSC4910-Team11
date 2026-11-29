import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import * as api from 'api';
import PageHeader from 'app/PageHeader';
import { useAuth } from 'auth/AuthContext';
import SelectMenu from 'components/forms/SelectMenu';
import StatePanel from 'components/feedback/StatePanel';
import Skeleton from 'components/feedback/Skeleton';
import useApiRequest from 'hooks/useApiRequest';
import ReportCell from '../components/ReportCell';
import ReportTabs from '../components/ReportTabs';
import { saveFile } from '../utils/format';
import './SalesReportsPage.css';
import './InvoicePage.css';

const PAGE_SIZE = 50;

const SPONSOR_CATEGORIES = [
  { value: 'all', label: 'All categories' },
  { value: 'applications', label: 'Driver applications' },
  { value: 'points', label: 'Point changes' },
  { value: 'passwords', label: 'Password changes' },
  { value: 'logins', label: 'Login attempts' },
];
const ADMIN_CATEGORIES = [...SPONSOR_CATEGORIES, { value: 'view_as', label: 'View As sessions' }];

const dateFormat = new Intl.DateTimeFormat('en-US', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'UTC',
});

function signed(points) {
  return points > 0 ? `+${points.toLocaleString('en-US')}` : points.toLocaleString('en-US');
}

/** The audit log: applications, point changes, password changes and sign-ins. */
export default function AuditReportPage() {
  const { user } = useAuth();
  const admin = user?.account_type === 'admin';
  const {
    data: options,
    status: optionsStatus,
    reload: reloadOptions,
  } = useApiRequest(
    useCallback(() => (admin ? api.getSalesReportOptions() : Promise.resolve({})), [admin]),
  );
  const [category, setCategory] = useState('all');
  const [sponsorId, setSponsorId] = useState('all');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [report, setReport] = useState(null);
  const [status, setStatus] = useState('idle');
  const [error, setError] = useState('');
  const [submitted, setSubmitted] = useState(null);
  const [page, setPage] = useState(1);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState('');
  const latest = useRef(0);
  const heading = useRef(null);

  useEffect(() => {
    document.title = 'Audit log | Good Driver Incentive Program';
  }, []);

  const categories = admin ? ADMIN_CATEGORIES : SPONSOR_CATEGORIES;
  const sponsorOptions = useMemo(
    () => [
      { value: 'all', label: 'All sponsors' },
      ...(options?.sponsors || []).map((sponsor) => ({
        value: String(sponsor.id),
        label: sponsor.name,
      })),
    ],
    [options?.sponsors],
  );
  const dateError =
    startDate && endDate && startDate > endDate
      ? 'Choose an end date on or after the start date.'
      : '';

  const run = async (nextPage = 1, scope = null) => {
    if (dateError && !scope) return;
    const pending = scope || { admin, category, sponsorId, startDate, endDate };
    const requestId = ++latest.current;
    setStatus('loading');
    setError('');
    setDownloadError('');
    try {
      const result = await api.getAuditReport({ ...pending, page: nextPage });
      if (requestId !== latest.current) return;
      setReport(result);
      setSubmitted(pending);
      setPage(nextPage);
      setStatus('ready');
      window.setTimeout(() => heading.current?.focus(), 0);
    } catch (failure) {
      if (requestId !== latest.current) return;
      setError(failure.message || 'The audit log could not be loaded.');
      setStatus('error');
    }
  };

  const download = async () => {
    if (!submitted || downloading) return;
    setDownloading(true);
    setDownloadError('');
    try {
      const { blob, filename } = await api.downloadAuditReport(submitted);
      saveFile(blob, filename);
    } catch (failure) {
      setDownloadError(failure.message || 'The audit log could not be downloaded. Try again.');
    } finally {
      setDownloading(false);
    }
  };

  const changed =
    submitted &&
    (submitted.category !== category ||
      submitted.sponsorId !== sponsorId ||
      submitted.startDate !== startDate ||
      submitted.endDate !== endDate);
  const scopeName = report?.scope?.sponsor_name || 'All sponsors';
  const categoryName =
    categories.find((option) => option.value === report?.scope?.category)?.label ||
    'All categories';

  return (
    <div className="reports-page">
      <PageHeader
        title="Audit log"
        subtitle={
          admin
            ? 'Applications, point changes, password changes and sign-ins across the program'
            : 'Applications, point changes, password changes and sign-ins for your drivers'
        }
        actions={<ReportTabs role={admin ? 'admin' : 'sponsor'} />}
      />
      <main className="reports-content">
        <p className="sr-only" role="status" aria-live="polite">
          {status === 'loading'
            ? 'Loading audit log'
            : status === 'ready'
              ? `Audit log ready. ${report?.count || 0} entries.`
              : error}
        </p>
        {admin && optionsStatus === 'loading' && !options && (
          <Skeleton className="reports-controls-skeleton" aria-label="Loading sponsors" />
        )}
        {admin && optionsStatus === 'error' && !options && (
          <StatePanel tone="error" title="Sponsors couldn't be loaded">
            <p>Check the server connection and try again.</p>
            <button className="button button-primary" type="button" onClick={reloadOptions}>
              Try again
            </button>
          </StatePanel>
        )}
        {(!admin || options) && (
          <section className="card reports-controls" aria-labelledby="audit-scope-heading">
            <div>
              <h2 id="audit-scope-heading">Report scope</h2>
              <p>
                Choose an audit category and an optional date range.
                {admin
                  ? ' Narrow it to one sponsor to see only its drivers and sponsor users.'
                  : ' Only drivers who have applied to or belonged to your organization are shown.'}
              </p>
            </div>
            <div className="reports-filter-grid">
              <label>
                <span>Category</span>
                <SelectMenu
                  label="Audit category"
                  value={category}
                  options={categories}
                  onChange={setCategory}
                />
              </label>
              {admin && (
                <label>
                  <span>Sponsor organization</span>
                  <SelectMenu
                    label="Sponsor organization"
                    value={sponsorId}
                    options={sponsorOptions}
                    onChange={setSponsorId}
                    searchable
                  />
                </label>
              )}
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
                onClick={() => run()}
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

        {status === 'idle' && (!admin || options) && (
          <StatePanel className="reports-state" title="Run the audit log">
            <p>Choose a category and date range, then run the report.</p>
          </StatePanel>
        )}
        {status === 'loading' && <Skeleton className="reports-table-skeleton" />}
        {status === 'error' && (
          <StatePanel className="reports-state" tone="error" title="Audit log couldn't be loaded">
            <p>{error}</p>
            <button className="button button-primary" type="button" onClick={() => run()}>
              Try again
            </button>
          </StatePanel>
        )}
        {report && status === 'ready' && (
          <section className="reports-results" aria-labelledby="audit-heading">
            <div className="invoice-heading">
              <div>
                <h2 ref={heading} tabIndex={-1} id="audit-heading">
                  {categoryName}
                </h2>
                <p className="reports-scope">
                  {scopeName} · {report.count.toLocaleString('en-US')}{' '}
                  {report.count === 1 ? 'entry' : 'entries'}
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
            {report.results.length === 0 ? (
              <StatePanel className="reports-state" title="No audit entries in this scope">
                <p>Try another category or a wider date range.</p>
              </StatePanel>
            ) : (
              <AuditTable rows={report.results} caption={`${categoryName}, ${scopeName}`} />
            )}
            {report.count > PAGE_SIZE && (
              <nav className="reports-pagination" aria-label="Audit log pages">
                <span className="reports-pagination-range">
                  Showing {((page - 1) * PAGE_SIZE + 1).toLocaleString('en-US')}–
                  {Math.min(
                    (page - 1) * PAGE_SIZE + report.results.length,
                    report.count,
                  ).toLocaleString('en-US')}{' '}
                  of {report.count.toLocaleString('en-US')} entries
                </span>
                <button
                  className="button"
                  type="button"
                  disabled={!report.previous}
                  onClick={() => run(page - 1, submitted)}
                >
                  Previous
                </button>
                <span>
                  Page {page} of {Math.ceil(report.count / PAGE_SIZE)}
                </span>
                <button
                  className="button"
                  type="button"
                  disabled={!report.next}
                  onClick={() => run(page + 1, submitted)}
                >
                  Next
                </button>
              </nav>
            )}
          </section>
        )}
      </main>
    </div>
  );
}

const COLUMNS = ['Date (UTC)', 'Category', 'Sponsor', 'User', 'Performed by', 'Action', 'Details'];

function AuditTable({ rows, caption }) {
  return (
    <div className="card reports-table-card">
      <table role="table">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr role="row">
            {COLUMNS.map((column) => (
              <th key={column} scope="col" role="columnheader">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr role="row" key={`${row.category}-${row.date}-${index}`}>
              <ReportCell label="Date (UTC)">
                <time dateTime={row.date}>{dateFormat.format(new Date(row.date))}</time>
              </ReportCell>
              <ReportCell label="Category">{row.category_label}</ReportCell>
              <ReportCell label="Sponsor">{row.sponsor || '—'}</ReportCell>
              <ReportCell label="User">
                <strong>{row.user}</strong>
              </ReportCell>
              <ReportCell label="Performed by">{row.actor || '—'}</ReportCell>
              <ReportCell label="Action">{row.action}</ReportCell>
              <ReportCell label="Details">
                <AuditDetails row={row} />
              </ReportCell>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AuditDetails({ row }) {
  const parts = [];
  if (row.points !== null && row.points !== undefined) {
    parts.push(
      <span
        key="points"
        className={row.points > 0 ? 'reports-points-positive' : 'reports-points-negative'}
      >
        {signed(row.points)} pts
      </span>,
    );
  }
  if (row.success !== null && row.success !== undefined) {
    parts.push(
      <span
        key="result"
        className={row.success ? 'reports-result-success' : 'reports-result-failure'}
      >
        {row.success ? 'Success' : 'Failure'}
      </span>,
    );
  }
  if (row.reason) parts.push(<span key="reason">{row.reason}</span>);
  if (parts.length === 0) return '—';
  return parts.reduce((all, part, index) => (index ? [...all, ' · ', part] : [part]), []);
}
