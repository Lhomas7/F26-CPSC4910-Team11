import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import * as api from 'api';
import { ApiError } from 'api';
import { useAuth } from 'auth/AuthContext';
import OrganizationPage from './OrganizationPage';

jest.mock('api', () => ({
  ...jest.requireActual('api/client'),
  getOrganization: jest.fn(),
  updateOrganization: jest.fn(),
  getTeam: jest.fn(),
  setTeamMemberActive: jest.fn(),
  getPricing: jest.fn(),
  updatePricing: jest.fn(),
  getPointLimits: jest.fn(),
  updatePointLimits: jest.fn(),
}));
jest.mock('auth/AuthContext');

const organization = {
  id: 1,
  name: 'Palmetto Freight',
  description: 'We haul produce.',
  website: 'https://palmetto.example.com',
  contact_email: 'hello@palmetto.example.com',
  contact_phone: '+18645550100',
};
const team = [
  {
    id: 1,
    name: 'Dana Whitfield',
    username: 'dana',
    email: 'd@x.com',
    is_active: true,
    is_self: true,
  },
  { id: 2, name: 'Lee Former', username: 'lee', email: 'l@x.com', is_active: true, is_self: false },
];

afterEach(() => jest.resetAllMocks());

describe('as a sponsor', () => {
  beforeEach(() => {
    useAuth.mockReturnValue({ user: { account_type: 'sponsor' } });
    api.getOrganization.mockResolvedValue(organization);
    api.getTeam.mockResolvedValue(team);
    api.getPricing.mockResolvedValue({ points_per_dollar: 100 });
    api.getPointLimits.mockResolvedValue({
      min_points_per_transaction: null,
      max_points_per_transaction: null,
    });
  });

  test('sets the minimum and maximum points per transaction', async () => {
    api.updatePointLimits.mockResolvedValue({
      min_points_per_transaction: 5,
      max_points_per_transaction: 500,
    });
    render(<OrganizationPage />);

    await userEvent.type(await screen.findByLabelText('Minimum points'), '5');
    await userEvent.type(screen.getByLabelText('Maximum points'), '500');
    await userEvent.click(screen.getByRole('button', { name: 'Save point limits' }));

    expect(api.updatePointLimits).toHaveBeenCalledWith({
      min_points_per_transaction: 5,
      max_points_per_transaction: 500,
    });
    expect(await screen.findByText(/must stay within these limits/)).toBeInTheDocument();
  });

  test('refuses a maximum below the minimum without calling the server', async () => {
    render(<OrganizationPage />);

    await userEvent.type(await screen.findByLabelText('Minimum points'), '50');
    await userEvent.type(screen.getByLabelText('Maximum points'), '10');
    await userEvent.click(screen.getByRole('button', { name: 'Save point limits' }));

    expect(screen.getByText('The maximum must be at least the minimum.')).toBeInTheDocument();
    expect(api.updatePointLimits).not.toHaveBeenCalled();
  });

  test('changes the point exchange rate', async () => {
    api.updatePricing.mockResolvedValue({ points_per_dollar: 250 });
    render(<OrganizationPage />);

    const rate = await screen.findByLabelText('Points per $1');
    await waitFor(() => expect(rate).toHaveValue(100));
    expect(screen.getByText('A $10.00 product costs 1,000 points.')).toBeInTheDocument();
    await userEvent.clear(rate);
    await userEvent.type(rate, '250');
    expect(screen.getByText('A $10.00 product costs 2,500 points.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Save exchange rate' }));

    expect(api.updatePricing).toHaveBeenCalledWith(250);
    expect(await screen.findByText(/now use 250 points per \$1/)).toBeInTheDocument();
  });

  test('refuses an out-of-range exchange rate without calling the server', async () => {
    render(<OrganizationPage />);

    const rate = await screen.findByLabelText('Points per $1');
    await waitFor(() => expect(rate).toHaveValue(100));
    await userEvent.clear(rate);
    await userEvent.type(rate, '0');
    await userEvent.click(screen.getByRole('button', { name: 'Save exchange rate' }));

    expect(api.updatePricing).not.toHaveBeenCalled();
    expect(screen.getByLabelText('Points per $1')).toHaveAttribute('aria-invalid', 'true');
  });

  test('saves updated organization details', async () => {
    api.updateOrganization.mockResolvedValue({ ...organization, description: 'New text' });
    render(<OrganizationPage />);

    const about = await screen.findByLabelText('About your program');
    await userEvent.clear(about);
    await userEvent.type(about, 'New text');
    await userEvent.click(screen.getByRole('button', { name: 'Save details' }));

    await waitFor(() =>
      expect(api.updateOrganization).toHaveBeenCalledWith(
        expect.objectContaining({ description: 'New text', name: 'Palmetto Freight' }),
      ),
    );
    expect(await screen.findByText(/details were saved/)).toBeInTheDocument();
  });

  test('saves a driver support contact', async () => {
    api.updateOrganization.mockImplementation(async (form) => ({ ...organization, ...form }));
    render(<OrganizationPage />);

    const group = await screen.findByRole('group', { name: 'Driver support contact' });
    await userEvent.type(within(group).getByLabelText('Contact name'), 'Jordan Lee');
    await userEvent.type(
      within(group).getByLabelText('Support email'),
      'help@palmetto.example.com',
    );
    await userEvent.click(screen.getByRole('button', { name: 'Save details' }));

    await waitFor(() =>
      expect(api.updateOrganization).toHaveBeenCalledWith(
        expect.objectContaining({
          support_contact_name: 'Jordan Lee',
          support_email: 'help@palmetto.example.com',
          support_phone: '',
        }),
      ),
    );
  });

  test('shows server validation errors next to the field', async () => {
    api.updateOrganization.mockRejectedValue(
      new ApiError('Enter a website address', 400, { website: ['Enter a valid URL.'] }),
    );
    render(<OrganizationPage />);

    await userEvent.click(await screen.findByRole('button', { name: 'Save details' }));

    expect(await screen.findByText('Enter a valid URL.')).toBeInTheDocument();
    expect(screen.getByLabelText('Website')).toHaveAttribute('aria-invalid', 'true');
  });

  test('deactivates a teammate after confirming the password', async () => {
    api.setTeamMemberActive.mockResolvedValue({ ...team[1], is_active: false });
    render(<OrganizationPage />);

    expect(await screen.findByText('This is you')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Deactivate Lee Former' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('Your current password'), 'secret-pass');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Deactivate account' }));

    await waitFor(() =>
      expect(api.setTeamMemberActive).toHaveBeenCalledWith(2, false, 'secret-pass'),
    );
    expect(await screen.findByText('Lee Former can no longer sign in.')).toBeInTheDocument();
    expect(screen.getByText('Deactivated')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reactivate Lee Former' })).toBeInTheDocument();
  });
});

describe('as a driver', () => {
  beforeEach(() => useAuth.mockReturnValue({ user: { account_type: 'driver' } }));

  test('shows the sponsor details read-only', async () => {
    api.getOrganization.mockResolvedValue(organization);
    render(<OrganizationPage />);

    expect(await screen.findByRole('heading', { name: 'Palmetto Freight' })).toBeInTheDocument();
    expect(screen.getByText('We haul produce.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'hello@palmetto.example.com' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save details' })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Driver support' })).not.toBeInTheDocument();
    expect(api.getTeam).not.toHaveBeenCalled();
  });

  test('shows the driver support contact when the sponsor set one', async () => {
    api.getOrganization.mockResolvedValue({
      ...organization,
      support_contact_name: 'Jordan Lee',
      support_email: 'help@palmetto.example.com',
      support_hours: 'Mon-Fri, 8am-5pm ET',
    });
    render(<OrganizationPage />);

    expect(await screen.findByRole('heading', { name: 'Driver support' })).toBeInTheDocument();
    expect(screen.getByText('Jordan Lee')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'help@palmetto.example.com' })).toHaveAttribute(
      'href',
      'mailto:help@palmetto.example.com',
    );
    expect(screen.getByText('Mon-Fri, 8am-5pm ET')).toBeInTheDocument();
  });

  test('explains when there is no sponsor yet', async () => {
    api.getOrganization.mockRejectedValue(new ApiError('You are not linked yet.', 404, {}));
    render(<OrganizationPage />);

    expect(await screen.findByText('You are not linked yet.')).toBeInTheDocument();
  });
});
