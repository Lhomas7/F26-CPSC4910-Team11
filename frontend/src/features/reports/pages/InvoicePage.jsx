import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import * as api from 'api';
import PageHeader from 'app/PageHeader';
import SelectMenu from 'components/forms/SelectMenu';
import StatePanel from 'components/feedback/StatePanel';
import Skeleton from 'components/feedback/Skeleton';
import useApiRequest from 'hooks/useApiRequest';
import ReportCell from '../components/ReportCell';
import ReportTabs from '../components/ReportTabs';
import { money, saveFile } from '../utils/format';
import './SalesReportsPage.css';
import './InvoicePage.css';

const EXPORT_FORMATS = [
  ['pdf', 'PDF'],
  ['csv', 'CSV'],
  ['html', 'HTML'],
];

const completedFormat = new Intl.DateTimeFormat('en-US', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'UTC',
});
const dayFormat = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeZone: 'UTC' });
const day = (value) => dayFormat.format(new Date(`${value}T00:00:00Z`));

function periodText(startDate, endDate) {
  if (startDate && endDate) return `${day(startDate)} – ${day(endDate)}`;
  if (startDate) return `From ${day(startDate)}`;
  if (endDate) return `Through ${day(endDate)}`;
  return 'All dates';
}

const ALL_SPONSORS = 'all';

/**
 * An administrator's itemized invoice: what each driver bought, and for how
 * much, for one sponsor or for every sponsor at once.
 */
export default function InvoicePage() {
  const {
    data: options,
    status: optionsStatus,
    reload: reloadOptions,
  } = useApiRequest(useCallback(() => api.getSalesReportOptions(), []));
  const [sponsorId, setSponsorId] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [invoice, setInvoice] = useState(null);
  const [status, setStatus] = useState('idle');
  const [error, setError] = useState('');
  const [submitted, setSubmitted] = useState(null);
  const [downloading, setDownloading] = useState('');
  const [downloadError, setDownloadError] = useState('');
  const latest = useRef(0);
  const heading = useRef(null);

  useEffect(() => {
    document.title = 'Sponsor invoices | Good Driver Incentive Program';
  }, []);

  const sponsorOptions = useMemo(
    () => [
      { value: '', label: 'Choose a sponsor' },
      { value: ALL_SPONSORS, label: 'All sponsors' },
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

  const run = async () => {
    if (!sponsorId || dateError) return;
    const scope = { sponsorId, startDate, endDate };
    const requestId = ++latest.current;
    setStatus('loading');
    setError('');
    setDownloadError('');
    try {
      const result = await api.getInvoice(scope);
      if (requestId !== latest.current) return;
      setInvoice(result);
      setSubmitted(scope);
      setStatus('ready');
      window.setTimeout(() => heading.current?.focus(), 0);
    } catch (failure) {
      if (requestId !== latest.current) return;
      setError(failure.message || 'The invoice could not be loaded.');
      setStatus('error');
    }
  };

  const download = async (format) => {
    if (!submitted || downloading) return;
    setDownloading(format);
    setDownloadError('');
    try {
      const { blob, filename } = await api.downloadInvoice(submitted, format);
      saveFile(blob, filename);
    } catch (failure) {
      setDownloadError(failure.message || 'The invoice could not be downloaded. Try again.');
    } finally {
      setDownloading('');
    }
  };

  const changed =
    submitted &&
    (submitted.sponsorId !== sponsorId ||
      submitted.startDate !== startDate ||
      submitted.endDate !== endDate);

  return (
    <div className="reports-page">
      <PageHeader
        title="Sponsor invoices"
        subtitle="Itemized purchases and prices for one sponsor or all of them, grouped by driver"
        actions={<ReportTabs role="admin" />}
      />
      <main className="reports-content">
        {optionsStatus === 'loading' && !options && (
          <Skeleton className="reports-controls-skeleton" aria-label="Loading sponsors" />
        )}
        {optionsStatus === 'error' && !options && (
          <StatePanel tone="error" title="Sponsors couldn't be loaded">
            <p>Check the server connection and try again.</p>
            <button className="button button-primary" type="button" onClick={reloadOptions}>
              Try again
            </button>
          </StatePanel>
        )}
        {options && (
          <section className="card reports-controls" aria-labelledby="invoice-scope-heading">
            <div>
              <h2 id="invoice-scope-heading">Invoice</h2>
              <p>
                Choose a sponsor, or all sponsors, and an optional billing period. Prices are the
                ones recorded when each driver checked out.
              </p>
            </div>
            <div className="reports-filter-grid">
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
                disabled={!sponsorId || Boolean(dateError) || status === 'loading'}
              >
                {status === 'loading' ? 'Building…' : 'Build invoice'}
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
          <StatePanel className="reports-state" title="Choose a sponsor">
            <p>Build an invoice to see each driver&apos;s purchased items, prices, and subtotal.</p>
          </StatePanel>
        )}
        {status === 'loading' && <Skeleton className="reports-table-skeleton" />}
        {status === 'error' && (
          <StatePanel className="reports-state" tone="error" title="Invoice couldn't be loaded">
            <p>{error}</p>
            <button className="button button-primary" type="button" onClick={run}>
              Try again
            </button>
          </StatePanel>
        )}
        {invoice && status === 'ready' && (
          <section className="reports-results" aria-labelledby="invoice-heading">
            <div className="invoice-heading">
              <div>
                <h2 ref={heading} tabIndex={-1} id="invoice-heading">
                  Invoice: {invoice.all_sponsors ? 'All sponsors' : invoice.sponsor.name}
                </h2>
                <p className="reports-scope">
                  {periodText(invoice.start_date, invoice.end_date)} ·{' '}
                  {invoice.sale_count.toLocaleString('en-US')}{' '}
                  {invoice.sale_count === 1 ? 'sale' : 'sales'}
                  {invoice.all_sponsors &&
                    ` · ${invoice.invoices.length} ${
                      invoice.invoices.length === 1 ? 'sponsor' : 'sponsors'
                    }`}
                </p>
              </div>
              <div className="invoice-downloads" role="group" aria-label="Download invoice">
                {EXPORT_FORMATS.map(([format, label]) => (
                  <button
                    key={format}
                    className="button"
                    type="button"
                    aria-disabled={Boolean(downloading)}
                    onClick={() => download(format)}
                  >
                    {downloading === format ? 'Preparing…' : `Download ${label}`}
                  </button>
                ))}
              </div>
            </div>
            {downloadError && (
              <p className="banner banner-error" role="alert">
                {downloadError}
              </p>
            )}
            {changed && (
              <p className="banner banner-warning">
                Selections changed. Build the invoice again to update it.
              </p>
            )}
            <div className="reports-summary-grid" role="group" aria-label="Invoice summary">
              <article className="stat reports-summary">
                <span className="stat-label">Total sales</span>
                <strong className="stat-value">{money(invoice.total_usd)}</strong>
                <small className="stat-note">
                  {invoice.sale_count.toLocaleString('en-US')}{' '}
                  {invoice.sale_count === 1 ? 'completed sale' : 'completed sales'}
                </small>
              </article>
              <article className="stat reports-summary">
                <span className="stat-label">Fee rate</span>
                <strong className="stat-value">{Number(invoice.fee_rate_percent)}%</strong>
                <small className="stat-note">Of each sale&apos;s recorded amount</small>
              </article>
              <article className="stat stat-highlight reports-summary">
                <span className="stat-label">Total fee due</span>
                <strong className="stat-value">{money(invoice.total_fee_usd, 4)}</strong>
                <small className="stat-note">Every driver&apos;s fee added together</small>
              </article>
            </div>
            {invoice.all_sponsors ? (
              invoice.invoices.length === 0 ? (
                <StatePanel className="reports-state" title="No completed sales in this period">
                  <p>Try a wider date range.</p>
                </StatePanel>
              ) : (
                <>
                  {invoice.invoices.map((one) => (
                    <section
                      key={one.sponsor.id}
                      className="invoice-sponsor"
                      aria-labelledby={`invoice-sponsor-${one.sponsor.id}`}
                    >
                      <h3 id={`invoice-sponsor-${one.sponsor.id}`} className="invoice-sponsor-name">
                        {one.sponsor.name}
                      </h3>
                      <SponsorInvoice invoice={one} nested />
                    </section>
                  ))}
                  <InvoiceTotal invoice={invoice} label="All sponsors total" />
                </>
              )
            ) : (
              <SponsorInvoice invoice={invoice} />
            )}
          </section>
        )}
      </main>
    </div>
  );
}

function InvoiceTotal({ invoice, label = 'Invoice total' }) {
  return (
    <dl className="card invoice-total">
      <div>
        <dt>{label}</dt>
        <dd>{money(invoice.total_usd)}</dd>
      </div>
      <div>
        <dt>Total fee due ({Number(invoice.fee_rate_percent)}%)</dt>
        <dd>{money(invoice.total_fee_usd, 4)}</dd>
      </div>
    </dl>
  );
}

/** One sponsor's drivers and total. `nested` when it is one of several on an all-sponsor invoice. */
function SponsorInvoice({ invoice, nested = false }) {
  const scope = nested ? `${invoice.sponsor.id}-` : '';
  return (
    <>
      {invoice.drivers.length === 0 ? (
        <StatePanel className="reports-state" title="No completed sales in this period">
          <p>Try a wider date range.</p>
        </StatePanel>
      ) : (
        invoice.drivers.map((group) => (
          <DriverInvoice
            key={group.driver.id}
            group={group}
            rate={invoice.fee_rate_percent}
            idPrefix={scope}
            Heading={nested ? 'h4' : 'h3'}
          />
        ))
      )}
      <InvoiceTotal
        invoice={invoice}
        label={nested ? `${invoice.sponsor.name} total` : 'Invoice total'}
      />
    </>
  );
}

function DriverInvoice({ group, rate, idPrefix = '', Heading = 'h3' }) {
  const headingId = `invoice-driver-${idPrefix}${group.driver.id}`;
  return (
    <section className="invoice-driver" aria-labelledby={headingId}>
      <header className="invoice-driver-header">
        <Heading id={headingId}>
          {group.driver.name} <small>@{group.driver.username}</small>
        </Heading>
        <p>
          {group.sale_count.toLocaleString('en-US')} {group.sale_count === 1 ? 'sale' : 'sales'} ·
          Subtotal <strong>{money(group.subtotal_usd)}</strong> · Fee ({Number(rate)}%){' '}
          <strong>{money(group.fee_usd, 4)}</strong>
        </p>
      </header>
      <div className="card reports-table-card">
        <table role="table">
          <caption className="sr-only">Items bought by {group.driver.name}</caption>
          <thead>
            <tr role="row">
              <th scope="col" role="columnheader">
                Sale
              </th>
              <th scope="col" role="columnheader">
                Completed (UTC)
              </th>
              <th scope="col" role="columnheader">
                Item
              </th>
              <th scope="col" role="columnheader">
                Unit price
              </th>
              <th scope="col" role="columnheader">
                Qty
              </th>
              <th scope="col" role="columnheader">
                Line total
              </th>
            </tr>
          </thead>
          <tbody>
            {group.items.map((item, index) => (
              <tr role="row" key={`${item.reference}-${index}`}>
                <ReportCell label="Sale">
                  <code className="reports-reference">{item.reference}</code>
                </ReportCell>
                <ReportCell label="Completed (UTC)">
                  <time dateTime={item.completed_at}>
                    {completedFormat.format(new Date(item.completed_at))}
                  </time>
                </ReportCell>
                <ReportCell label="Item">{item.product_name}</ReportCell>
                <ReportCell label="Unit price">{money(item.unit_price_usd)}</ReportCell>
                <ReportCell label="Qty">{item.quantity.toLocaleString('en-US')}</ReportCell>
                <ReportCell label="Line total">{money(item.line_total_usd)}</ReportCell>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
