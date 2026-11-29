import { fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import * as api from 'api';
import PointTrackingReportPage from './PointTrackingReportPage';
import { saveFile } from '../utils/format';

jest.mock('api');
jest.mock('../utils/format', () => ({
  ...jest.requireActual('../utils/format'),
  saveFile: jest.fn(),
}));

const report = {
  scope: { sponsor_name: 'Alpha Logistics', driver_id: null },
  summary: { driver_count: 2, change_count: 2, points_added: 100, points_removed: 30 },
  drivers: [
    {
      driver: { id: 8, name: 'Alice Driver', username: 'alice.driver', status: 'approved' },
      total_points: 70,
      period_change: 70,
      changes: [
        {
          id: 2,
          date: '2026-11-20T14:00:00Z',
          points: -30,
          type: 'purchase',
          type_label: 'Purchase',
          changed_by: 'Alice Driver',
          reason: 'Order #4',
        },
        {
          id: 1,
          date: '2026-11-03T14:00:00Z',
          points: 100,
          type: 'adjustment',
          type_label: 'Adjustment',
          changed_by: 'Ann Alpha',
          reason: 'Safe week',
        },
      ],
    },
    {
      driver: { id: 9, name: 'Dana Driver', username: 'dana.driver', status: 'dropped' },
      total_points: 15,
      period_change: 0,
      changes: [],
    },
  ],
};

function renderPage() {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <PointTrackingReportPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  api.getPointReportOptions.mockResolvedValue({
    drivers: [
      { id: 8, name: 'Alice Driver', username: 'alice.driver', status: 'approved' },
      { id: 9, name: 'Dana Driver', username: 'dana.driver', status: 'dropped' },
    ],
  });
  api.getPointReport.mockResolvedValue(report);
  api.downloadPointReport.mockResolvedValue({ blob: new Blob(['x']), filename: 'points.csv' });
});

afterEach(() => jest.clearAllMocks());

test('shows each driver with total points and every point change', async () => {
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Run report' }));

  const alice = await screen.findByRole('region', { name: /Alice Driver/ });
  expect(within(alice).getByText('70', { selector: 'strong' })).toBeInTheDocument();
  expect(within(alice).getByText('+100')).toBeInTheDocument();
  expect(within(alice).getByText('Ann Alpha')).toBeInTheDocument();
  expect(within(alice).getByText('Safe week')).toBeInTheDocument();
  expect(within(alice).getByText('-30')).toBeInTheDocument();
  const dana = screen.getByRole('region', { name: /Dana Driver/ });
  expect(within(dana).getByText(/Former driver/)).toBeInTheDocument();
  expect(within(dana).getByText('No point changes in this period.')).toBeInTheDocument();
});

test('narrows to one driver and a date range, then downloads the CSV', async () => {
  renderPage();
  fireEvent.click(await screen.findByRole('button', { name: 'Driver' }));
  fireEvent.click(screen.getByRole('option', { name: /Alice Driver/ }));
  fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-11-01' } });
  fireEvent.change(screen.getByLabelText('Through'), { target: { value: '2026-11-30' } });
  fireEvent.click(screen.getByRole('button', { name: 'Run report' }));

  await screen.findByRole('region', { name: /Alice Driver/ });
  const scope = { driverId: '8', startDate: '2026-11-01', endDate: '2026-11-30' };
  expect(api.getPointReport).toHaveBeenCalledWith(scope);

  fireEvent.click(screen.getByRole('button', { name: 'Download CSV' }));
  expect(await screen.findByRole('button', { name: 'Download CSV' })).toBeInTheDocument();
  expect(api.downloadPointReport).toHaveBeenCalledWith(scope);
  expect(saveFile).toHaveBeenCalled();
});
