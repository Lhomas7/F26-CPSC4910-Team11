import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import * as api from 'api';
import { useAuth } from 'auth/AuthContext';
import AuditReportPage from './AuditReportPage';
import { saveFile } from '../utils/format';

jest.mock('api');
jest.mock('auth/AuthContext');
jest.mock('../utils/format', () => ({
  ...jest.requireActual('../utils/format'),
  saveFile: jest.fn(),
}));

const report = {
  count: 2,
  next: null,
  previous: null,
  scope: { category: 'all', sponsor_id: 1, sponsor_name: 'Alpha Logistics' },
  results: [
    {
      date: '2026-11-20T14:00:00Z',
      category: 'points',
      category_label: 'Point changes',
      sponsor: 'Alpha Logistics',
      user: 'Alice Driver',
      actor: 'Ann Alpha',
      action: 'Adjustment',
      points: 50,
      reason: 'Safe week',
      success: null,
    },
    {
      date: '2026-11-19T14:00:00Z',
      category: 'logins',
      category_label: 'Login attempts',
      sponsor: 'Alpha Logistics',
      user: 'rex.driver',
      actor: '',
      action: 'Sign-in attempt',
      points: null,
      reason: '',
      success: false,
    },
  ],
};

async function renderPage(role) {
  useAuth.mockReturnValue({ user: { account_type: role } });
  render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AuditReportPage />
    </MemoryRouter>,
  );
  // Let the sponsor-list request settle.
  await act(() => Promise.resolve());
}

beforeEach(() => {
  api.getSalesReportOptions.mockResolvedValue({
    sponsors: [{ id: 1, name: 'Alpha Logistics' }],
    drivers: [],
  });
  api.getAuditReport.mockResolvedValue(report);
  api.downloadAuditReport.mockResolvedValue({ blob: new Blob(['x']), filename: 'audit-log.csv' });
});

afterEach(() => jest.clearAllMocks());

test('a sponsor runs the audit log for their own drivers', async () => {
  await renderPage('sponsor');

  expect(screen.queryByRole('button', { name: 'Sponsor organization' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Audit category' }));
  fireEvent.click(screen.getByRole('option', { name: 'Point changes' }));
  fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-11-01' } });
  fireEvent.click(screen.getByRole('button', { name: 'Run report' }));

  const table = await screen.findByRole('table');
  expect(api.getAuditReport).toHaveBeenCalledWith({
    admin: false,
    category: 'points',
    sponsorId: 'all',
    startDate: '2026-11-01',
    endDate: '',
    page: 1,
  });
  expect(within(table).getByText('Alice Driver')).toBeInTheDocument();
  expect(within(table).getByText('+50 pts')).toBeInTheDocument();
  expect(within(table).getByText('Safe week')).toBeInTheDocument();
  expect(within(table).getByText('Failure')).toBeInTheDocument();
  expect(api.getSalesReportOptions).not.toHaveBeenCalled();
});

test('an administrator can choose a sponsor and download the CSV', async () => {
  await renderPage('admin');

  fireEvent.click(await screen.findByRole('button', { name: 'Sponsor organization' }));
  fireEvent.click(screen.getByRole('option', { name: 'Alpha Logistics' }));
  fireEvent.click(screen.getByRole('button', { name: 'Run report' }));
  await screen.findByRole('table');
  expect(api.getAuditReport).toHaveBeenCalledWith(
    expect.objectContaining({ admin: true, sponsorId: '1' }),
  );

  fireEvent.click(screen.getByRole('button', { name: 'Download CSV' }));
  expect(await screen.findByRole('button', { name: 'Download CSV' })).toBeInTheDocument();
  expect(api.downloadAuditReport).toHaveBeenCalledWith(
    expect.objectContaining({ admin: true, sponsorId: '1' }),
  );
  expect(saveFile).toHaveBeenCalled();
});

test('an end date before the start date blocks the report', async () => {
  await renderPage('sponsor');

  fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-11-10' } });
  fireEvent.change(screen.getByLabelText('Through'), { target: { value: '2026-11-01' } });

  expect(screen.getByRole('alert')).toHaveTextContent('end date on or after');
  expect(screen.getByRole('button', { name: 'Run report' })).toBeDisabled();
});
