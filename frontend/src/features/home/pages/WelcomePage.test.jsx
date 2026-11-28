import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import * as api from 'api';
import { useAuth } from 'auth/AuthContext';
import { ActiveSponsorProvider } from 'features/sponsors';
import WelcomePage from './WelcomePage';

jest.mock('api');
jest.mock('auth/AuthContext');

const recent = [
  {
    id: 1,
    driver: 4,
    driver_name: 'Jamie Rivera',
    point_change: 50,
    reason: 'Clean inspection',
    changed_by_name: 'Pat Sponsor',
    changed_at: '2026-10-01T12:00:00Z',
  },
];

beforeEach(() => {
  useAuth.mockReturnValue({ user: null });
  api.getDrivers.mockResolvedValue([]);
  api.getMySponsors.mockResolvedValue({ active_sponsor_id: null, memberships: [] });
  api.getPointHistory.mockResolvedValue([]);
  api.getPurchases.mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
  api.getAdminUsers.mockResolvedValue([]);
  api.getAdminSponsorOrganizations.mockResolvedValue([]);
});

afterEach(() => jest.clearAllMocks());

/** As in the app shell, only drivers have the sponsor context. */
function renderWelcomePage({ asDriver = false } = {}) {
  const page = asDriver ? (
    <ActiveSponsorProvider>
      <WelcomePage />
    </ActiveSponsorProvider>
  ) : (
    <WelcomePage />
  );
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      {page}
    </MemoryRouter>,
  );
}

test('renders the welcome copy and anonymous CTAs', () => {
  renderWelcomePage();

  expect(screen.getByRole('heading', { level: 1, name: 'Welcome' })).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Sign in' })).toHaveAttribute('href', '/login');
  expect(screen.getByRole('link', { name: 'Create an account' })).toHaveAttribute(
    'href',
    '/login?tab=register',
  );
  expect(screen.queryByRole('link', { name: 'Go to drivers' })).not.toBeInTheDocument();
});

test('greets a signed-in user by name', async () => {
  useAuth.mockReturnValue({
    user: { name: 'Jamie Rivera', username: 'jamie.rivera', account_type: 'driver' },
  });
  renderWelcomePage({ asDriver: true });

  expect(
    screen.getByRole('heading', { level: 2, name: 'Welcome back, Jamie Rivera' }),
  ).toBeInTheDocument();
  expect(await screen.findByText("You aren't with any sponsor yet.")).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Apply to a sponsor' })).toHaveAttribute(
    'href',
    '/sponsors',
  );
  expect(screen.queryByText(/rewards truck drivers for driving well/i)).not.toBeInTheDocument();
});

test('a sponsor gets role-specific driver and points actions', async () => {
  useAuth.mockReturnValue({
    user: { name: 'Ava Chen', username: 'ava.chen', account_type: 'sponsor' },
  });
  renderWelcomePage();

  expect(screen.getByRole('link', { name: 'Go to drivers' })).toHaveAttribute('href', '/drivers');
  expect(screen.getByRole('link', { name: 'View points' })).toHaveAttribute('href', '/points');
  expect(await screen.findByText('No drivers are waiting.')).toBeInTheDocument();
});

test('a driver sees each sponsor separately, with no combined total, and recent activity', async () => {
  useAuth.mockReturnValue({
    user: { name: 'Jamie Rivera', username: 'jamie.rivera', account_type: 'driver' },
  });
  api.getMySponsors.mockResolvedValue({
    active_sponsor_id: 3,
    memberships: [
      { sponsor: { id: 3, name: 'Palmetto Freight' }, status: 'approved', point_balance: 50 },
      { sponsor: { id: 5, name: 'Upstate Logistics' }, status: 'approved', point_balance: 1200 },
      { sponsor: { id: 7, name: 'Coastal Carriers' }, status: 'pending' },
    ],
  });
  api.getPointHistory.mockResolvedValue(recent);
  renderWelcomePage({ asDriver: true });

  expect(screen.queryByRole('link', { name: 'Go to drivers' })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: /^My profile/ })).toHaveAttribute('href', '/account');
  expect(screen.getByRole('link', { name: /^My points/ })).toHaveAttribute('href', '/points');
  expect(screen.getByRole('link', { name: /^Catalog/ })).toHaveAttribute('href', '/catalog');
  expect(screen.getByRole('link', { name: /^Purchases/ })).toHaveAttribute('href', '/purchases');
  expect(screen.getByRole('link', { name: 'Apply to more sponsors' })).toHaveAttribute(
    'href',
    '/sponsors',
  );
  const standings = await screen.findByRole('region', { name: 'Your sponsors' });
  expect(standings).toHaveTextContent('Palmetto Freight50 pts');
  expect(standings).toHaveTextContent('Upstate Logistics1,200 pts');
  expect(standings).toHaveTextContent('Coastal CarriersPending approval');
  expect(screen.getByText('Shopping now')).toBeInTheDocument();
  expect(screen.queryByText(/across every sponsor/i)).not.toBeInTheDocument();
  expect(screen.queryByText(/1,250/)).not.toBeInTheDocument();
  expect(screen.getByText('Clean inspection')).toBeInTheDocument();
  expect(api.getPointHistory).toHaveBeenCalledWith({ limit: 5 });
  expect(api.getDrivers).not.toHaveBeenCalled();
});

test('a driver whose applications are all pending is told who must approve them', async () => {
  useAuth.mockReturnValue({
    user: { name: 'Jamie Rivera', username: 'jamie.rivera', account_type: 'driver' },
  });
  api.getMySponsors.mockResolvedValue({
    active_sponsor_id: null,
    memberships: [{ sponsor: { id: 3, name: 'Palmetto Freight' }, status: 'pending' }],
  });
  renderWelcomePage({ asDriver: true });

  expect(await screen.findByRole('status')).toHaveTextContent(
    'Palmetto Freight must approve your application',
  );
});

test('a sponsor dashboard lists pending applications and recent driver activity', async () => {
  useAuth.mockReturnValue({
    user: { name: 'Ava Chen', username: 'ava.chen', account_type: 'sponsor' },
  });
  api.getDrivers.mockResolvedValue([
    { id: 4, name: 'Jamie Rivera', status: 'approved', point_balance: 50 },
    { id: 8, name: 'Morgan Chen', status: 'pending', point_balance: 0 },
  ]);
  api.getPointHistory.mockResolvedValue(recent);
  renderWelcomePage();

  expect(await screen.findByRole('link', { name: 'Review Morgan Chen' })).toHaveAttribute(
    'href',
    '/drivers/8',
  );
  expect(screen.getByText('Clean inspection')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Jamie Rivera' })).toHaveAttribute('href', '/drivers/4');
});

test('an admin gets account counts and shortcuts', async () => {
  useAuth.mockReturnValue({
    user: { name: 'Sam Admin', username: 'sam.admin', account_type: 'admin' },
  });
  api.getAdminUsers.mockResolvedValue([
    { id: 1, role: 'driver', sponsor_orgs: [], is_active: false },
    { id: 2, role: 'driver', sponsor_orgs: [{ id: 3, name: 'Alpha' }], is_active: true },
    { id: 3, role: 'sponsor', is_active: true },
    { id: 4, role: 'admin', is_active: true },
  ]);
  api.getAdminSponsorOrganizations.mockResolvedValue([{ id: 3, name: 'Palmetto Freight' }]);
  renderWelcomePage();

  expect(screen.getByRole('link', { name: 'Manage users' })).toHaveAttribute('href', '/users');
  expect(await screen.findByText('Drivers without a sponsor')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Add user' })).toHaveAttribute('href', '/users/new');
  expect(screen.getByText('Inactive accounts')).toBeInTheDocument();
  expect(screen.getByText('Sponsor organizations')).toBeInTheDocument();
  expect(api.getDrivers).not.toHaveBeenCalled();
});

/** The section headings in reading order, as a screen reader would list them. */
function headingOrder() {
  return screen.getAllByRole('heading').map((heading) => heading.textContent);
}

test.each([
  ['driver', true],
  ['sponsor', false],
  ['admin', false],
])('a %s sees Quick actions directly under the welcome header', async (role, asDriver) => {
  useAuth.mockReturnValue({
    user: { name: 'Sam Lee', username: 'sam.lee', account_type: role, company: 'Palmetto' },
  });
  renderWelcomePage({ asDriver });

  await screen.findByRole('heading', { name: 'Quick actions' });
  const order = headingOrder();
  expect(order.indexOf('Quick actions')).toBe(order.indexOf('Welcome back, Sam Lee') + 1);
});

const purchase = (id, completedAt, items, totalPoints) => ({
  id,
  reference: `REDEMPTION-${id}`,
  status: 'completed',
  completed_at: completedAt,
  total_points: totalPoints,
  items: items.map(([name, quantity], index) => ({
    id: index + 1,
    product_name: name,
    quantity,
    unit_points: 100,
  })),
});

function signInDriver(previousSignIn) {
  useAuth.mockReturnValue({
    user: {
      name: 'Jamie Rivera',
      username: 'jamie.rivera',
      account_type: 'driver',
      session: { previous_sign_in: previousSignIn },
    },
  });
  api.getMySponsors.mockResolvedValue({
    active_sponsor_id: 3,
    memberships: [
      { sponsor: { id: 3, name: 'Palmetto Freight' }, status: 'approved', point_balance: 50 },
    ],
  });
}

test('a driver sees their recent purchases with a link to all of them', async () => {
  signInDriver(null);
  api.getPurchases.mockResolvedValue({
    count: 2,
    results: [
      purchase(
        12,
        '2026-11-20T15:00:00Z',
        [
          ['Travel Mug', 1],
          ['Safety Jacket', 1],
        ],
        2495,
      ),
      purchase(11, '2026-11-02T15:00:00Z', [['Road Atlas', 1]], 900),
    ],
  });
  renderWelcomePage({ asDriver: true });

  const card = await screen.findByRole('region', { name: 'Recent purchases' });
  expect(api.getPurchases).toHaveBeenCalledWith(1);
  expect(within(card).getByRole('link', { name: /Travel Mug and 1 more/ })).toHaveAttribute(
    'href',
    '/purchases/12',
  );
  expect(within(card).getByText('2,495 pts')).toBeInTheDocument();
  expect(within(card).getByText(/2 items/)).toBeInTheDocument();
  expect(within(card).getByText(/1 item$/)).toBeInTheDocument();
  expect(within(card).getByRole('link', { name: 'See all purchases' })).toHaveAttribute(
    'href',
    '/purchases',
  );
  // Without a previous visit there is nothing to compare against.
  expect(screen.queryByRole('heading', { name: 'Since your last visit' })).not.toBeInTheDocument();
  expect(screen.queryByText('New')).not.toBeInTheDocument();
});

test('activity since the last visit is summarized and marked new', async () => {
  signInDriver('2026-11-10T12:00:00Z');
  api.getPointHistory.mockResolvedValue([
    { ...recent[0], id: 2, reason: 'Safe week', changed_at: '2026-11-15T12:00:00Z' },
    { ...recent[0], id: 1, reason: 'Clean inspection', changed_at: '2026-11-01T12:00:00Z' },
  ]);
  api.getPurchases.mockResolvedValue({
    count: 1,
    results: [purchase(12, '2026-11-20T15:00:00Z', [['Travel Mug', 1]], 2495)],
  });
  renderWelcomePage({ asDriver: true });

  const summary = await screen.findByRole('region', { name: 'Since your last visit' });
  expect(summary).toHaveTextContent('1 point change and 1 purchase');
  expect(screen.getAllByText('New')).toHaveLength(2);
  const activity = screen.getByRole('region', { name: 'Recent point activity' });
  const entry = (reason) =>
    within(activity)
      .getAllByRole('listitem')
      .find((item) => within(item).queryByText(reason));
  expect(within(entry('Safe week')).getByText('New')).toBeInTheDocument();
  expect(within(entry('Clean inspection')).queryByText('New')).not.toBeInTheDocument();
  const purchases = screen.getByRole('region', { name: 'Recent purchases' });
  expect(within(purchases).getByText('New')).toBeInTheDocument();
});

test('a quiet stretch says nothing is new', async () => {
  signInDriver('2026-11-25T12:00:00Z');
  api.getPointHistory.mockResolvedValue(recent);
  renderWelcomePage({ asDriver: true });

  expect(await screen.findByRole('region', { name: 'Since your last visit' })).toHaveTextContent(
    /Nothing new since/,
  );
});
