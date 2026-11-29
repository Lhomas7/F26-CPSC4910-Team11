import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import * as api from 'api';
import { useAuth } from 'auth/AuthContext';
import DriverListPage from './DriverListPage';

jest.mock('api');
jest.mock('auth/AuthContext');

const drivers = [
  {
    id: 4,
    username: 'jamie.rivera',
    name: 'Jamie Rivera',
    status: 'approved',
    point_balance: 125,
    email: 'jamie@example.com',
    phone_number: '+18645550123',
  },
  { id: 8, username: 'morgan.chen', name: 'Morgan Chen', status: 'pending', point_balance: 0 },
];

function renderPage(initialEntries) {
  return render(
    <MemoryRouter
      initialEntries={initialEntries}
      future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
    >
      <DriverListPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  // Saved reasons stay unloaded unless a test opts in, so they never update late.
  api.getBehaviors.mockReturnValue(new Promise(() => {}));
  useAuth.mockReturnValue({ user: { account_type: 'sponsor', company: 'Palmetto Freight' } });
  api.getDrivers.mockResolvedValue(drivers);
  api.getSponsorMfaSetting.mockResolvedValue({ driver_mfa_required: false });
});

afterEach(() => jest.clearAllMocks());

test('shows the sponsor overview, visible usernames, and whole-card driver links', async () => {
  renderPage();

  expect(await screen.findByRole('heading', { name: 'Driver directory' })).toBeInTheDocument();
  expect(screen.getByText('125', { selector: '.drivers-summary strong' })).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'View Jamie Rivera' })).toHaveAttribute(
    'href',
    '/drivers/4',
  );
  expect(screen.getByRole('link', { name: 'View Morgan Chen' })).toHaveAttribute(
    'href',
    '/drivers/8',
  );
  expect(screen.getByText('@jamie.rivera')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Link driver' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'Organization driver settings' })).toBeInTheDocument();
});

test('searches by driver name and filters enrollment status', async () => {
  renderPage();
  await screen.findByRole('heading', { name: 'Driver directory' });

  fireEvent.change(screen.getByLabelText('Search drivers'), { target: { value: 'Jamie' } });
  expect(screen.getByRole('link', { name: 'View Jamie Rivera' })).toBeInTheDocument();
  expect(screen.queryByRole('link', { name: 'View Morgan Chen' })).not.toBeInTheDocument();

  fireEvent.change(screen.getByLabelText('Search drivers'), { target: { value: '' } });
  fireEvent.click(screen.getByRole('button', { name: /^Pending 1$/ }));
  expect(screen.queryByRole('link', { name: 'View Jamie Rivera' })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'View Morgan Chen' })).toBeInTheDocument();
});

test('searches by driver username without case sensitivity', async () => {
  renderPage();
  await screen.findByRole('heading', { name: 'Driver directory' });

  fireEvent.change(screen.getByLabelText('Search drivers'), { target: { value: 'MORGAN.CHEN' } });

  expect(screen.queryByRole('link', { name: 'View Jamie Rivera' })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'View Morgan Chen' })).toBeInTheDocument();
});

test('gives an empty sponsor a clear next action', async () => {
  api.getDrivers.mockResolvedValue([]);
  renderPage();

  expect(await screen.findByRole('heading', { name: 'No drivers linked yet' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Link driver' }));
  expect(screen.getByRole('dialog', { name: 'Link a driver' })).toBeInTheDocument();
  expect(screen.getByLabelText('Driver username')).toBeInTheDocument();
});

test('uses summary cards as synchronized status filters', async () => {
  renderPage();
  await screen.findByRole('heading', { name: 'Driver directory' });

  fireEvent.click(screen.getByRole('button', { name: /Pending 1 Show pending only/ }));

  expect(screen.queryByRole('link', { name: 'View Jamie Rivera' })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'View Morgan Chen' })).toBeInTheDocument();
  expect(screen.getAllByRole('button', { name: /Pending 1/ })).toHaveLength(2);
  screen.getAllByRole('button', { name: /Pending 1/ }).forEach((button) => {
    expect(button).toHaveAttribute('aria-pressed', 'true');
  });
  expect(screen.getByText('Showing 1 of 2 drivers')).toBeInTheDocument();
});

test('links a driver from the modal and announces the pending enrollment', async () => {
  const linkedDriver = {
    id: 12,
    username: 'alex.moreno',
    name: 'Alex Moreno',
    status: 'pending',
    point_balance: 0,
  };
  api.getDrivers.mockResolvedValueOnce(drivers).mockResolvedValueOnce([...drivers, linkedDriver]);
  api.linkDriver.mockResolvedValue(linkedDriver);
  renderPage();
  await screen.findByRole('heading', { name: 'Driver directory' });

  fireEvent.click(screen.getByRole('button', { name: 'Link driver' }));
  fireEvent.change(screen.getByLabelText('Driver username'), {
    target: { value: '  alex.moreno  ' },
  });
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Link driver' }));

  await waitFor(() => expect(api.linkDriver).toHaveBeenCalledWith('alex.moreno'));
  expect(await screen.findByRole('status')).toHaveTextContent(
    '@alex.moreno was invited to Palmetto Freight and is waiting for approval.',
  );
  expect(screen.getByRole('link', { name: 'View Alex Moreno' })).toBeInTheDocument();
});

test('shows an error state and retries loading', async () => {
  api.getDrivers
    .mockRejectedValueOnce(new Error('Network unavailable'))
    .mockResolvedValueOnce(drivers);
  renderPage();

  expect(screen.getByRole('heading', { level: 1, name: 'Drivers' })).toBeInTheDocument();
  expect(
    await screen.findByRole('heading', { name: "Drivers couldn't be loaded" }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  await waitFor(() => expect(api.getDrivers).toHaveBeenCalledTimes(2));
  expect(await screen.findByRole('heading', { name: 'Driver directory' })).toBeInTheDocument();
});

test('keeps the page identity visible while drivers are loading', () => {
  api.getDrivers.mockReturnValue(new Promise(() => {}));
  renderPage();

  expect(screen.getByRole('heading', { level: 1, name: 'Drivers' })).toBeInTheDocument();
  expect(screen.getByLabelText('Loading drivers')).toBeInTheDocument();
});

test('shows a dedicated no-match state and clears active criteria', async () => {
  renderPage();
  await screen.findByRole('heading', { name: 'Driver directory' });

  fireEvent.change(screen.getByLabelText('Search drivers'), { target: { value: 'nobody-here' } });
  expect(
    screen.getByRole('heading', { name: 'No drivers match “nobody-here”' }),
  ).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: 'Clear search and filters' }));
  expect(screen.getByRole('link', { name: 'View Jamie Rivera' })).toBeInTheDocument();
});

test('displays a route success notice after a completed enrollment change', async () => {
  renderPage([
    {
      pathname: '/drivers',
      state: { notice: 'Jamie Rivera was dropped. The reason has been saved.' },
    },
  ]);

  expect(await screen.findByRole('status')).toHaveTextContent(
    'Jamie Rivera was dropped. The reason has been saved.',
  );
});

test('sorts drivers by point total in either direction', async () => {
  api.getDrivers.mockResolvedValue([
    ...drivers,
    { id: 9, username: 'alex.ito', name: 'Alex Ito', status: 'approved', point_balance: 300 },
  ]);
  renderPage();
  await screen.findByRole('heading', { name: 'Driver directory' });
  const order = () =>
    screen.getAllByRole('link', { name: /^View / }).map((link) => link.textContent);

  expect(order()).toEqual(['Alex Ito', 'Jamie Rivera', 'Morgan Chen']);

  fireEvent.change(screen.getByLabelText('Sort'), { target: { value: 'points-desc' } });
  expect(order()).toEqual(['Alex Ito', 'Jamie Rivera', 'Morgan Chen']);

  fireEvent.change(screen.getByLabelText('Sort'), { target: { value: 'points-asc' } });
  expect(order()).toEqual(['Morgan Chen', 'Jamie Rivera', 'Alex Ito']);

  // Sorting applies within the current search and filters.
  fireEvent.click(screen.getByRole('button', { name: /^Approved 2$/ }));
  expect(order()).toEqual(['Jamie Rivera', 'Alex Ito']);
});

test("lists each driver's contact info as email and phone links", async () => {
  renderPage();

  const jamie = await screen.findByRole('list', { name: 'Contact Jamie Rivera' });
  expect(within(jamie).getByRole('link', { name: 'jamie@example.com' })).toHaveAttribute(
    'href',
    'mailto:jamie@example.com',
  );
  expect(within(jamie).getByRole('link', { name: '+18645550123' })).toHaveAttribute(
    'href',
    'tel:+18645550123',
  );
  expect(
    within(screen.getByRole('list', { name: 'Contact Morgan Chen' })).getByText('No contact info'),
  ).toBeInTheDocument();
});

describe('bulk point adjustments', () => {
  const approved = [
    drivers[0],
    { id: 9, username: 'sam.lee', name: 'Sam Lee', status: 'approved', point_balance: 3 },
    drivers[1],
  ];

  beforeEach(() => {
    api.getDrivers.mockResolvedValue(approved);
  });

  test('only approved drivers can be selected and the action needs a selection', async () => {
    renderPage();

    expect(
      await screen.findByRole('checkbox', { name: 'Select Jamie Rivera' }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('checkbox', { name: 'Select Morgan Chen' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Adjust points for selected' })).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'Select all approved' }));
    expect(screen.getByText(/2 selected/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Clear selection' }));
    expect(screen.queryByText(/\d+ selected/)).not.toBeInTheDocument();
  });

  test('awards the selected drivers with one reason', async () => {
    api.adjustDriversPoints.mockResolvedValue({ adjusted: 2, results: [] });
    renderPage();

    fireEvent.click(await screen.findByRole('button', { name: 'Select all approved' }));
    fireEvent.click(screen.getByRole('button', { name: 'Adjust points for selected' }));
    const dialog = screen.getByRole('dialog', { name: 'Adjust points for 2 drivers' });

    fireEvent.click(within(dialog).getByRole('button', { name: 'Award 2 drivers' }));
    expect(within(dialog).getByText('Enter a whole number greater than zero.')).toBeInTheDocument();
    expect(within(dialog).getByText('Enter a reason for this adjustment.')).toBeInTheDocument();
    expect(api.adjustDriversPoints).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText('Points per driver'), {
      target: { value: '20' },
    });
    fireEvent.change(within(dialog).getByLabelText('Reason'), {
      target: { value: '  Holiday   bonus ' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Award 2 drivers' }));

    expect(await screen.findByText('Awarded 20 points to 2 drivers.')).toBeInTheDocument();
    expect(api.adjustDriversPoints).toHaveBeenCalledWith([4, 9], 20, 'Holiday bonus');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  test('checks balances before a deduction and shows server refusals', async () => {
    api.adjustDriversPoints.mockRejectedValue({
      message: 'Request failed',
      data: { point_change: ['Sam Lee: Not enough points.'], detail: 'No points were changed.' },
    });
    renderPage();

    fireEvent.click(await screen.findByRole('button', { name: 'Select all approved' }));
    fireEvent.click(screen.getByRole('button', { name: 'Adjust points for selected' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Deduct points' }));
    fireEvent.change(within(dialog).getByLabelText('Points per driver'), {
      target: { value: '5' },
    });
    fireEvent.change(within(dialog).getByLabelText('Reason'), { target: { value: 'Late logs' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Deduct from 2 drivers' }));

    expect(within(dialog).getByText('Sam Lee only has 3 points.')).toBeInTheDocument();
    expect(api.adjustDriversPoints).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText('Points per driver'), {
      target: { value: '2' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Deduct from 2 drivers' }));

    expect(await within(dialog).findByText('Sam Lee: Not enough points.')).toBeInTheDocument();
    expect(within(dialog).getByText('No points were changed.')).toBeInTheDocument();
    await waitFor(() =>
      expect(api.adjustDriversPoints).toHaveBeenCalledWith([4, 9], -2, 'Late logs'),
    );
  });
});
