import { readJson, request } from './client';

function queryString(values) {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '' && value !== 'all') {
      params.set(key, String(value));
    }
  });
  return params.toString();
}

export function getSalesReportOptions(sponsorId = 'all') {
  const query = queryString({ sponsor_id: sponsorId });
  return request(`/reports/sales/options/${query ? `?${query}` : ''}`).then(readJson);
}

/** The query filters shared by the on-screen report and its export. */
function scopeParams({ groupBy, sponsorId, driverId, view, startDate, endDate }) {
  return {
    group_by: groupBy,
    sponsor_id: sponsorId,
    driver_id: driverId,
    // Summary is the server default, so it is left out of the query.
    view: view === 'detail' ? view : undefined,
    start_date: startDate,
    end_date: endDate,
  };
}

export function getSalesReport({ sponsorId = 'all', driverId = 'all', page = 1, ...scope }) {
  const query = queryString({ ...scopeParams({ sponsorId, driverId, ...scope }), page });
  return request(`/reports/sales/?${query}`).then(readJson);
}

export async function downloadSalesReport(scope, format, signal) {
  const { groupBy } = scope;
  const query = queryString({ ...scopeParams(scope), file_format: format });
  const response = await request(`/reports/sales/export/?${query}`, { signal });
  if (!response.ok) await readJson(response);
  const disposition = response.headers.get('Content-Disposition');
  const filename = disposition?.match(/filename="([a-z0-9-]+\.(?:csv|xlsx|pdf|html))"/i)?.[1];
  const fallback =
    format === 'csv-utf8' ? `sales-by-${groupBy}-utf8.csv` : `sales-by-${groupBy}.${format}`;
  return { blob: await response.blob(), filename: filename || fallback };
}

export function getInvoice({ sponsorId, startDate, endDate }) {
  const query = invoiceQuery({ sponsorId, startDate, endDate });
  return request(`/reports/invoices/?${query}`).then(readJson);
}

// Unlike sales filters, invoices require an explicit "all" sponsor scope.
function invoiceQuery({ sponsorId, startDate, endDate }, format) {
  const params = new URLSearchParams(
    queryString({ start_date: startDate, end_date: endDate, file_format: format }),
  );
  if (sponsorId) params.set('sponsor_id', String(sponsorId));
  return params.toString();
}

export async function downloadInvoice({ sponsorId, startDate, endDate }, format) {
  const query = invoiceQuery({ sponsorId, startDate, endDate }, format);
  const response = await request(`/reports/invoices/export/?${query}`);
  if (!response.ok) await readJson(response);
  const disposition = response.headers.get('Content-Disposition');
  const filename = disposition?.match(/filename="([a-z0-9-]+\.(?:csv|pdf|html))"/i)?.[1];
  return { blob: await response.blob(), filename: filename || `invoice.${format}` };
}

/** Filters for an audit log report. Sponsors' reports are always their own organization. */
function auditParams({ category, sponsorId, startDate, endDate }) {
  return {
    category,
    sponsor_id: sponsorId,
    start_date: startDate,
    end_date: endDate,
  };
}

const auditBase = (admin) => (admin ? '/reports/audit/' : '/reports/sponsor/audit/');

export function getAuditReport({ admin = false, page = 1, ...scope }) {
  const query = queryString({ ...auditParams(admin ? scope : { ...scope, sponsorId: '' }), page });
  return request(`${auditBase(admin)}?${query}`).then(readJson);
}

export async function downloadAuditReport({ admin = false, ...scope }) {
  const query = queryString({
    ...auditParams(admin ? scope : { ...scope, sponsorId: '' }),
    file_format: 'csv',
  });
  const response = await request(`${auditBase(admin)}export/?${query}`);
  if (!response.ok) await readJson(response);
  const disposition = response.headers.get('Content-Disposition');
  const filename = disposition?.match(/filename="([a-z0-9_-]+\.csv)"/i)?.[1];
  return { blob: await response.blob(), filename: filename || 'audit-log.csv' };
}

export function getPointReportOptions() {
  return request('/reports/sponsor/points/options/').then(readJson);
}

function pointParams({ driverId, startDate, endDate }) {
  return { driver_id: driverId, start_date: startDate, end_date: endDate };
}

export function getPointReport(scope) {
  const query = queryString(pointParams(scope));
  return request(`/reports/sponsor/points/${query ? `?${query}` : ''}`).then(readJson);
}

export async function downloadPointReport(scope) {
  const query = queryString({ ...pointParams(scope), file_format: 'csv' });
  const response = await request(`/reports/sponsor/points/export/?${query}`);
  if (!response.ok) await readJson(response);
  const disposition = response.headers.get('Content-Disposition');
  const filename = disposition?.match(/filename="([a-z0-9_-]+\.csv)"/i)?.[1];
  return { blob: await response.blob(), filename: filename || 'driver-point-tracking.csv' };
}
