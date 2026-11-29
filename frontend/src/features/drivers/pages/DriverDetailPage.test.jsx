import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';

import { useAuth } from 'auth/AuthContext';
import * as api from 'api';
import { ApiError } from 'api/client';
import DriverDetailPage from './DriverDetailPage';

jest.mock('auth/AuthContext');
jest.mock('api');

const driver = {
  id: 7,
  user: 12,
  username: 'jamie.rivera',
  name: 'Jamie Rivera',
  sponsor: 3,
  sponsor_name: 'Palmetto Freight',
  status: 'approved',
  point_balance: 125,
};

const history = [
  {
    id: 2,
    driver: 7,
    driver_name: 'Jamie Rivera',
    point_change: -10,
    reason: 'Late log',
    changed_by_name: 'Pat Sponsor',
    changed_at: '2026-10-05T12:00:00Z',
    can_undo: true,
  },
  {
    id: 1,
    driver: 7,
    driver_name: 'Jamie Rivera',
    point_change: 135,
    reason: 'Clean inspection',
    changed_by_name: 'Pat Sponsor',
    changed_at: '2026-10-01T12:00:00Z',
    can_undo: false,
  },
];

function DriversListStub() {
  return <p>{useLocation().state?.notice}</p>;
}

function renderDetail() {
  return render(
    <MemoryRouter
      initialEntries={['/drivers/7']}
      future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
    >
      <Routes>
        <Route path="/drivers/:driverId" element={<DriverDetailPage />} />
        <Route path="/drivers" element={<DriversListStub />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  // Saved reasons stay unloaded unless a test opts in, so they never update late.
  api.getBehaviors.mockReturnValue(new Promise(() => {}));
  useAuth.mockReturnValue({ user: { account_type: 'sponsor' } });
  api.getDriver.mockResolvedValue(driver);
  api.getPointHistory.mockResolvedValue(history);
  api.getDriverNotes.mockResolvedValue([]);
  api.getPointTimeline.mockResolvedValue(timeline);
});

afterEach(() => jest.clearAllMocks());

const timeline = {
  points: [
    { changed_at: '2026-10-04T14:00:00Z', point_change: 150, balance: 150 },
    { changed_at: '2026-10-05T14:00:00Z', point_change: -25, balance: 125 },
  ],
  balance: 125,
};

test('charts the balance over time with an accessible summary and table', async () => {
  renderDetail();

  const chart = await screen.findByRole('img', { name: /point balance over 2 changes/i });
  expect(chart).toHaveAccessibleName(/Current balance 125 points; highest 150 points/);
  expect(
    screen.getByRole('table', { name: 'Point balance after each change' }),
  ).toBeInTheDocument();
  expect(api.getPointTimeline).toHaveBeenCalledWith('7');
});

test('shows sponsor controls, the current balance and the point history', async () => {
  renderDetail();

  expect(
    await screen.findByRole('heading', { level: 1, name: 'Jamie Rivera' }),
  ).toBeInTheDocument();
  expect(screen.getByText('@jamie.rivera')).toBeInTheDocument();
  expect(screen.getByText('Palmetto Freight')).toBeInTheDocument();
  expect(screen.getByLabelText('Current balance: 125 points')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'Adjust points' })).toBeInTheDocument();
  expect(await screen.findByText('Late log')).toBeInTheDocument();
  expect(screen.getByText('Clean inspection')).toBeInTheDocument();
  expect(screen.getByText('Deduction')).toBeInTheDocument();
  expect(
    screen.getByText('Award', { selector: '.point-history-type.badge-success' }),
  ).toBeInTheDocument();
  expect(screen.getAllByText(/Pat Sponsor/)[0]).toHaveTextContent(/^Pat Sponsor · Oct 5/);
  expect(api.getPointHistory).toHaveBeenCalledWith({ driver: '7' });
});

test('does not offer adjustments until a pending driver is approved', async () => {
  api.getDriver.mockResolvedValue({ ...driver, status: 'pending', point_balance: 0 });
  renderDetail();

  expect(await screen.findByRole('button', { name: 'Approve driver' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Reject application' })).toBeInTheDocument();
  expect(
    screen.getByText('Point adjustments are unavailable until this driver is approved'),
  ).toBeInTheDocument();
  expect(screen.queryByRole('heading', { name: 'Adjust points' })).not.toBeInTheDocument();
});

test('approves a pending driver through the dedicated action', async () => {
  api.getDriver.mockResolvedValue({ ...driver, status: 'pending', point_balance: 0 });
  api.approveDriver.mockResolvedValue({ ...driver, status: 'approved', point_balance: 0 });
  renderDetail();

  fireEvent.click(await screen.findByRole('button', { name: 'Approve driver' }));

  await waitFor(() => expect(api.approveDriver).toHaveBeenCalledWith('7'));
  expect(await screen.findByRole('heading', { name: 'Adjust points' })).toBeInTheDocument();
  expect(screen.getByRole('status')).toHaveTextContent('Jamie Rivera is approved');
});

test('shows point history failures and allows retrying', async () => {
  api.getPointHistory.mockRejectedValueOnce(new Error('History service unavailable'));
  renderDetail();

  expect(await screen.findByText("Point history couldn't be loaded")).toBeInTheDocument();
  expect(screen.getByText(/Everything else on this page is current/)).toBeInTheDocument();
  api.getPointHistory.mockResolvedValueOnce(history);
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));

  expect(await screen.findByText('Late log')).toBeInTheDocument();
  expect(api.getPointHistory).toHaveBeenCalledTimes(2);
});

test('keeps the detail page identity visible while the driver is loading', () => {
  api.getDriver.mockReturnValue(new Promise(() => {}));
  api.getPointHistory.mockReturnValue(new Promise(() => {}));
  renderDetail();

  expect(screen.getByRole('heading', { level: 1, name: 'Driver details' })).toBeInTheDocument();
  expect(screen.getByLabelText('Loading driver details')).toBeInTheDocument();
});

test('shows the organization-safe not-found state for a missing driver', async () => {
  api.getDriver.mockRejectedValue(Object.assign(new Error('Not found'), { status: 404 }));
  renderDetail();

  expect(
    await screen.findByRole('heading', { name: "That driver isn't in your organization" }),
  ).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Back to drivers' })).toHaveAttribute('href', '/drivers');
});

test('shows a temporary driver failure and retries without leaving the page', async () => {
  api.getDriver
    .mockRejectedValueOnce(new Error('Service unavailable'))
    .mockResolvedValueOnce(driver);
  renderDetail();

  expect(
    await screen.findByRole('heading', { name: "This driver couldn't be loaded" }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));

  expect(
    await screen.findByRole('heading', { level: 1, name: 'Jamie Rivera' }),
  ).toBeInTheDocument();
  expect(api.getDriver).toHaveBeenCalledTimes(2);
});

test('shows the approved empty-history state', async () => {
  api.getPointHistory.mockResolvedValue([]);
  renderDetail();

  expect(await screen.findByText('No point changes for Jamie Rivera yet.')).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'Adjust points' })).toBeInTheDocument();
});

test('rejecting a pending driver requires a reason and returns to the list', async () => {
  api.getDriver.mockResolvedValue({ ...driver, status: 'pending', point_balance: 0 });
  api.removeDriver.mockResolvedValue({
    id: 1,
    driver: 7,
    action: 'rejected',
    reason: 'Missing CDL',
  });
  renderDetail();

  fireEvent.click(await screen.findByRole('button', { name: 'Reject application' }));
  const dialog = screen.getByRole('dialog', { name: 'Reject Jamie Rivera?' });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Reject application' }));
  expect(screen.getByRole('alert')).toHaveTextContent('Enter a reason for rejecting this driver.');
  expect(api.removeDriver).not.toHaveBeenCalled();

  fireEvent.change(screen.getByLabelText('Reason for rejecting'), {
    target: { value: 'Missing CDL' },
  });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Reject application' }));

  await waitFor(() => expect(api.removeDriver).toHaveBeenCalledWith(7, 'Missing CDL'));
  expect(
    await screen.findByText('Jamie Rivera was rejected. The reason has been saved.'),
  ).toBeInTheDocument();
});

test('dropping an approved driver shows server reason errors', async () => {
  api.removeDriver.mockRejectedValue(
    Object.assign(new Error('Bad request'), {
      data: { reason: ['Reasons must be 500 characters or fewer.'] },
    }),
  );
  renderDetail();

  fireEvent.click(await screen.findByRole('button', { name: 'Drop driver' }));
  fireEvent.change(screen.getByLabelText('Reason for dropping'), { target: { value: 'Too long' } });
  fireEvent.click(screen.getByRole('button', { name: 'Drop from organization' }));

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Reasons must be 500 characters or fewer.',
  );
});

test('edits driver details and shows only the changed fields being sent', async () => {
  api.updateDriverProfile.mockResolvedValue({
    ...driver,
    phone_number: '+18645550199',
    employee_id: 'EMP-204',
    hire_date: '2024-03-01',
  });
  renderDetail();

  const details = await screen.findByRole('region', { name: 'Driver details' });
  expect(within(details).getAllByText('Not recorded')).toHaveLength(5);
  fireEvent.click(within(details).getByRole('button', { name: 'Edit details' }));

  const dialog = await screen.findByRole('dialog', { name: 'Edit Jamie Rivera' });
  fireEvent.change(within(dialog).getByLabelText('Phone'), {
    target: { value: '864-555-0199' },
  });
  fireEvent.change(within(dialog).getByLabelText('Employee ID'), { target: { value: 'EMP-204' } });
  fireEvent.change(within(dialog).getByLabelText('Hire date'), { target: { value: '2024-03-01' } });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Save details' }));

  await waitFor(() =>
    expect(api.updateDriverProfile).toHaveBeenCalledWith(7, {
      phone_number: '864-555-0199',
      employee_id: 'EMP-204',
      hire_date: '2024-03-01',
    }),
  );
  expect(await screen.findByText("Jamie Rivera's details were saved.")).toBeInTheDocument();
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(within(details).getByText('EMP-204')).toBeInTheDocument();
  expect(within(details).getByText('Mar 1, 2024')).toBeInTheDocument();
  expect(within(details).getByRole('link', { name: '+18645550199' })).toHaveAttribute(
    'href',
    'tel:+18645550199',
  );
});

test('shows server field errors in the edit dialog', async () => {
  api.updateDriverProfile.mockRejectedValue(
    new ApiError('Bad request', 400, { phone_number: ['Enter a valid phone number.'] }),
  );
  renderDetail();

  fireEvent.click(await screen.findByRole('button', { name: 'Edit details' }));
  const dialog = await screen.findByRole('dialog', { name: 'Edit Jamie Rivera' });
  fireEvent.change(within(dialog).getByLabelText('Phone'), { target: { value: '12' } });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Save details' }));

  expect(await within(dialog).findByText('Enter a valid phone number.')).toBeInTheDocument();
  expect(within(dialog).getByLabelText('Phone')).toHaveAttribute('aria-invalid', 'true');
});

test('undoes a deduction after confirming and refreshes the balance and history', async () => {
  api.undoPointChange.mockResolvedValue({ id: 2, balance: 135 });
  renderDetail();

  expect(
    await screen.findByRole('button', { name: 'Undo deduction of 10 points: Late log' }),
  ).toBeInTheDocument();
  // Only changes the server allows to be undone get the button.
  expect(screen.getAllByRole('button', { name: /^Undo / })).toHaveLength(1);
  api.getPointHistory.mockResolvedValue([history[1]]);
  fireEvent.click(screen.getByRole('button', { name: 'Undo deduction of 10 points: Late log' }));

  const dialog = screen.getByRole('dialog', { name: 'Undo this deduction?' });
  expect(api.undoPointChange).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Undo change' }));

  expect(
    await screen.findByText('The 10-point deduction was undone and the points were returned.'),
  ).toBeInTheDocument();
  expect(api.undoPointChange).toHaveBeenCalledWith(2);
  expect(screen.getByLabelText('Current balance: 135 points')).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByText('Late log')).not.toBeInTheDocument());
  // The balance chart is refreshed along with the history.
  expect(api.getPointTimeline).toHaveBeenCalledTimes(2);
});

test('shows why an award could not be undone', async () => {
  api.getPointHistory.mockResolvedValue([{ ...history[1], can_undo: true }]);
  api.undoPointChange.mockRejectedValue(
    new ApiError('The driver has already spent these points, so this award cannot be undone.', 400),
  );
  renderDetail();

  fireEvent.click(
    await screen.findByRole('button', { name: 'Undo award of 135 points: Clean inspection' }),
  );
  fireEvent.click(screen.getByRole('button', { name: 'Undo change' }));

  expect(await screen.findByRole('alert')).toHaveTextContent('already spent these points');
  expect(screen.getByText('Clean inspection')).toBeInTheDocument();
});

test('labels reward purchases and explains they cannot be undone', async () => {
  api.getPointHistory.mockResolvedValue([
    {
      ...history[0],
      id: 3,
      reason: 'Reward purchase: Travel Mug',
      is_purchase: true,
      can_undo: false,
    },
    history[0],
  ]);
  renderDetail();

  expect(await screen.findByText('Reward purchase')).toBeInTheDocument();
  expect(screen.getByText('Reward purchases can’t be undone.')).toBeInTheDocument();
  expect(screen.getAllByRole('button', { name: /^Undo / })).toHaveLength(1);
  expect(
    screen.getByRole('button', { name: 'Undo deduction of 10 points: Late log' }),
  ).toBeInTheDocument();
});

test("shows the driver's email and phone in their details", async () => {
  api.getDriver.mockResolvedValue({
    ...driver,
    email: 'jamie@example.com',
    phone_number: '+18645550123',
  });
  renderDetail();

  const details = await screen.findByRole('region', { name: 'Driver details' });
  expect(within(details).getByRole('link', { name: 'jamie@example.com' })).toHaveAttribute(
    'href',
    'mailto:jamie@example.com',
  );
  expect(within(details).getByRole('link', { name: '+18645550123' })).toHaveAttribute(
    'href',
    'tel:+18645550123',
  );
});

test('shows the internal notes panel for pending and approved drivers', async () => {
  api.getDriver.mockResolvedValue({ ...driver, status: 'pending', point_balance: 0 });
  renderDetail();

  expect(await screen.findByRole('heading', { name: 'Internal notes' })).toBeInTheDocument();
  expect(await screen.findByText('No notes about Jamie Rivera yet.')).toBeInTheDocument();
  expect(api.getDriverNotes).toHaveBeenCalledWith(7);
});

test('a sponsor can view as an approved driver after confirming', async () => {
  const startImpersonation = jest.fn().mockResolvedValue({});
  useAuth.mockReturnValue({
    user: { account_type: 'sponsor', name: 'Pat Sponsor' },
    startImpersonation,
  });
  renderDetail();

  fireEvent.click(await screen.findByRole('button', { name: 'View as driver' }));
  const dialog = await screen.findByRole('dialog', { name: 'View as Jamie Rivera?' });
  expect(within(dialog).getByText(/stay signed in as Pat Sponsor/)).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole('button', { name: 'View as driver' }));

  await waitFor(() => expect(startImpersonation).toHaveBeenCalledWith('7', api.startSponsorViewAs));
});

test('pending drivers cannot be viewed as', async () => {
  api.getDriver.mockResolvedValue({ ...driver, status: 'pending' });
  renderDetail();

  await screen.findByRole('heading', { name: 'Jamie Rivera', level: 2 });
  expect(screen.queryByRole('button', { name: 'View as driver' })).not.toBeInTheDocument();
});
