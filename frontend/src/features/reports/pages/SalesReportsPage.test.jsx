import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import * as api from 'api';
import { useAuth } from 'auth/AuthContext';
import SalesReportsPage from './SalesReportsPage';

jest.mock('api');
jest.mock('auth/AuthContext');

const options = {
  sponsors: [
    { id: 1, name: 'Alpha Logistics' },
    { id: 2, name: 'Beta Transit' },
  ],
  drivers: [],
};

const sponsorReport = {
  count: 2,
  next: null,
  previous: null,
  summary: {
    sale_count: 4,
    gross_sales_usd: '140.00',
    project_share_usd: '1.4000',
    project_share_rate_percent: '1.00',
  },
  results: [
    {
      sponsor: { id: 1, name: 'Alpha Logistics' },
      sale_count: 3,
      gross_sales_usd: '40.00',
      project_share_usd: '0.4000',
    },
    {
      sponsor: { id: 2, name: 'Beta Transit' },
      sale_count: 1,
      gross_sales_usd: '100.00',
      project_share_usd: '1.0000',
    },
  ],
};

function renderPage() {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <SalesReportsPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  useAuth.mockReturnValue({ user: { account_type: 'admin' } });
  api.getSalesReportOptions.mockResolvedValue(options);
  api.getSalesReport.mockResolvedValue(sponsorReport);
});

afterEach(() => jest.clearAllMocks());

test('runs an all-sponsor report and displays audited totals', async () => {
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Run report' }));
  expect(await screen.findByText('Alpha Logistics')).toBeInTheDocument();
  expect(screen.getByText('$140.00')).toBeInTheDocument();
  expect(screen.getByText('$1.40')).toBeInTheDocument();
  expect(api.getSalesReport).toHaveBeenCalledWith({
    groupBy: 'sponsor',
    sponsorId: 'all',
    driverId: 'all',
    view: 'summary',
    startDate: '',
    endDate: '',
    page: 1,
  });
});

test('exports the displayed report scope after changing a draft filter', async () => {
  api.downloadSalesReport.mockRejectedValue(new Error('Download failed'));
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Run report' }));
  const exportButton = await screen.findByRole('button', { name: 'Export report' });
  fireEvent.click(screen.getByRole('button', { name: 'Sponsor organization' }));
  fireEvent.click(screen.getByRole('option', { name: 'Alpha Logistics' }));
  fireEvent.click(exportButton);

  const dialog = screen.getByRole('dialog', { name: 'Export sales report' });
  expect(within(dialog).getByRole('button', { name: 'Download CSV (UTF-8)' })).toBeInTheDocument();
  expect(
    within(dialog).getByRole('button', { name: 'Download CSV (Excel-compatible)' }),
  ).toBeInTheDocument();
  expect(within(dialog).getByRole('button', { name: 'Download HTML' })).toBeInTheDocument();
  expect(within(dialog).getByRole('button', { name: 'Download PDF' })).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Download Excel' }));
  expect(await within(dialog).findByRole('alert')).toHaveTextContent('Download failed');
  expect(api.downloadSalesReport).toHaveBeenCalledWith(
    expect.objectContaining({ groupBy: 'sponsor', sponsorId: 'all', driverId: 'all' }),
    'xlsx',
    expect.any(AbortSignal),
  );
});

test('loads selected sponsor drivers and runs one-driver scope', async () => {
  api.getSalesReportOptions.mockResolvedValueOnce(options).mockResolvedValueOnce({
    ...options,
    drivers: [{ id: 8, name: 'Alice Driver', username: 'alice.driver' }],
  });
  api.getSalesReport.mockResolvedValue({
    ...sponsorReport,
    count: 1,
    results: [
      {
        driver: { id: 8, name: 'Alice Driver', username: 'alice.driver' },
        sponsor: { id: 1, name: 'Alpha Logistics' },
        sale_count: 2,
        gross_sales_usd: '34.95',
        project_share_usd: '0.3495',
      },
    ],
  });
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Report type' }));
  fireEvent.click(screen.getByRole('option', { name: 'Sales by driver' }));
  fireEvent.click(screen.getByRole('button', { name: 'Sponsor organization' }));
  fireEvent.click(screen.getByRole('option', { name: 'Alpha Logistics' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Driver' })).toBeEnabled());
  fireEvent.click(screen.getByRole('button', { name: 'Driver' }));
  fireEvent.click(screen.getByRole('option', { name: /Alice Driver/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Run report' }));
  const table = await screen.findByRole('table');
  expect(within(table).getByText('@alice.driver')).toBeInTheDocument();
  expect(api.getSalesReport).toHaveBeenCalledWith({
    groupBy: 'driver',
    sponsorId: '1',
    driverId: '8',
    view: 'summary',
    startDate: '',
    endDate: '',
    page: 1,
  });
});

test('shows empty and retry states', async () => {
  api.getSalesReport.mockResolvedValueOnce({
    ...sponsorReport,
    count: 0,
    summary: {
      ...sponsorReport.summary,
      sale_count: 0,
      gross_sales_usd: '0.00',
      project_share_usd: '0.0000',
    },
    results: [],
  });
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Run report' }));
  expect(await screen.findByText('No completed sales in this scope')).toBeInTheDocument();
});

test('does not load report data for a non-admin', () => {
  useAuth.mockReturnValue({ user: { account_type: 'driver' } });
  renderPage();
  expect(screen.getByRole('heading', { name: /don't have access/i })).toBeInTheDocument();
  expect(api.getSalesReportOptions).not.toHaveBeenCalled();
  expect(api.getSalesReport).not.toHaveBeenCalled();
});

test('pagination keeps the submitted scope after draft filters change', async () => {
  api.getSalesReport.mockResolvedValue({ ...sponsorReport, count: 51, next: '/page2' });
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Run report' }));
  await screen.findByRole('table');
  fireEvent.click(screen.getByRole('button', { name: 'Report type' }));
  fireEvent.click(screen.getByRole('option', { name: 'Sales by driver' }));
  expect(screen.getByText(/Selections changed/)).toBeInTheDocument();
  expect(within(screen.getByRole('table')).getByText('Alpha Logistics')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Next' }));
  await waitFor(() =>
    expect(api.getSalesReport).toHaveBeenLastCalledWith({
      groupBy: 'sponsor',
      sponsorId: 'all',
      driverId: 'all',
      view: 'summary',
      startDate: '',
      endDate: '',
      page: 2,
    }),
  );
});

test('retry keeps the failed scope after draft selections change', async () => {
  api.getSalesReport.mockRejectedValueOnce(new Error('Unavailable'));
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Run report' }));
  await screen.findByRole('heading', { name: "Sales report couldn't be loaded" });
  fireEvent.click(screen.getByRole('button', { name: 'Report type' }));
  fireEvent.click(screen.getByRole('option', { name: 'Sales by driver' }));
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  await screen.findByRole('table');
  expect(api.getSalesReport).toHaveBeenLastCalledWith({
    groupBy: 'sponsor',
    sponsorId: 'all',
    driverId: 'all',
    view: 'summary',
    startDate: '',
    endDate: '',
    page: 1,
  });
});

test('access denial removes previously displayed financial data', async () => {
  api.getSalesReport
    .mockResolvedValueOnce(sponsorReport)
    .mockRejectedValueOnce(Object.assign(new Error('Denied'), { status: 403 }));
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Run report' }));
  await screen.findByRole('table');
  fireEvent.click(screen.getByRole('button', { name: 'Run report' }));
  await screen.findByRole('heading', { name: /don't have access/i });
  expect(screen.queryByText('$140.00')).not.toBeInTheDocument();
});

test('an identity change discards an outstanding report response', async () => {
  let resolve;
  api.getSalesReport.mockReturnValueOnce(
    new Promise((done) => {
      resolve = done;
    }),
  );
  const view = renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Run report' }));
  useAuth.mockReturnValue({ user: { id: 99, account_type: 'admin' } });
  view.rerender(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <SalesReportsPage />
    </MemoryRouter>,
  );
  await act(async () => resolve(sponsorReport));
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
  expect(screen.queryByText('$140.00')).not.toBeInTheDocument();
});

test('detail view lists each sale inside the chosen date range', async () => {
  api.getSalesReport.mockResolvedValue({
    ...sponsorReport,
    count: 1,
    scope: {
      group_by: 'sponsor',
      view: 'detail',
      start_date: '2026-11-01',
      end_date: '2026-11-30',
    },
    results: [
      {
        id: 41,
        reference: 'REDEMPTION-41',
        completed_at: '2026-11-10T15:30:00Z',
        gross_sales_usd: '20.00',
        project_share_usd: '0.2000',
        sponsor: { id: 1, name: 'Alpha Logistics' },
        driver: { id: 8, name: 'Alice Driver', username: 'alice.driver' },
      },
    ],
  });
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Report view' }));
  fireEvent.click(screen.getByRole('option', { name: 'Detail (each sale)' }));
  fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-11-01' } });
  fireEvent.change(screen.getByLabelText('Through'), { target: { value: '2026-11-30' } });
  fireEvent.click(screen.getByRole('button', { name: 'Run report' }));

  const table = await screen.findByRole('table');
  expect(within(table).getByText('REDEMPTION-41')).toBeInTheDocument();
  expect(within(table).getByText('Alice Driver')).toBeInTheDocument();
  expect(within(table).getByText('$0.20')).toBeInTheDocument();
  expect(
    screen.getByText(/Each sale · Nov 1, 2026 – Nov 30, 2026/, { selector: 'p' }),
  ).toBeInTheDocument();
  expect(api.getSalesReport).toHaveBeenCalledWith({
    groupBy: 'sponsor',
    sponsorId: 'all',
    driverId: 'all',
    view: 'detail',
    startDate: '2026-11-01',
    endDate: '2026-11-30',
    page: 1,
  });
});

test('a backwards date range cannot be run', async () => {
  renderPage();
  fireEvent.change(await screen.findByLabelText('From'), { target: { value: '2026-11-20' } });
  fireEvent.change(screen.getByLabelText('Through'), { target: { value: '2026-11-10' } });

  expect(screen.getByRole('alert')).toHaveTextContent('end date on or after the start date');
  expect(screen.getByRole('button', { name: 'Run report' })).toBeDisabled();
  expect(api.getSalesReport).not.toHaveBeenCalled();
});

test('sales by driver can be run for one driver across every sponsor', async () => {
  api.getSalesReportOptions.mockResolvedValue({
    ...options,
    drivers: [{ id: 8, name: 'Alice Driver', username: 'alice.driver' }],
  });
  api.getSalesReport.mockResolvedValue({
    ...sponsorReport,
    count: 2,
    results: [
      {
        driver: { id: 8, name: 'Alice Driver', username: 'alice.driver' },
        sponsor: { id: 1, name: 'Alpha Logistics' },
        sale_count: 2,
        gross_sales_usd: '34.95',
        project_share_usd: '0.3495',
      },
      {
        driver: { id: 8, name: 'Alice Driver', username: 'alice.driver' },
        sponsor: { id: 2, name: 'Beta Transit' },
        sale_count: 1,
        gross_sales_usd: '50.00',
        project_share_usd: '0.5000',
      },
    ],
  });
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Report type' }));
  fireEvent.click(screen.getByRole('option', { name: 'Sales by driver' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Driver' })).toBeEnabled());
  fireEvent.click(screen.getByRole('button', { name: 'Driver' }));
  fireEvent.click(screen.getByRole('option', { name: /Alice Driver/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Run report' }));

  const table = await screen.findByRole('table');
  expect(within(table).getByText('Beta Transit')).toBeInTheDocument();
  expect(
    screen.getByText(/All organizations · Alice Driver @alice.driver/, { selector: 'p' }),
  ).toBeInTheDocument();
  expect(api.getSalesReport).toHaveBeenCalledWith(
    expect.objectContaining({ groupBy: 'driver', sponsorId: 'all', driverId: '8' }),
  );
});
