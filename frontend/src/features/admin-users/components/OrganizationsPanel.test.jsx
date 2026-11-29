import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';

import * as api from 'api';
import OrganizationsPanel from './OrganizationsPanel';

jest.mock('api');

const alpha = {
  id: 1,
  name: 'Alpha Logistics',
  points_per_dollar: 100,
  min_points_per_transaction: null,
  max_points_per_transaction: null,
  contact_email: '',
  website: '',
  is_active: true,
  sponsor_count: 2,
  driver_count: 5,
};

beforeEach(() => api.getAdminOrganizationDetails.mockResolvedValue([alpha]));
afterEach(() => jest.clearAllMocks());

test('lists organizations with their counts', async () => {
  render(<OrganizationsPanel />);

  const row = await screen.findByRole('listitem');
  expect(within(row).getByText(/2 sponsor users · 5 approved drivers/)).toBeInTheDocument();
  expect(within(row).getByText('Active')).toBeInTheDocument();
});

test('adds an organization and shows field errors from the server', async () => {
  api.createAdminOrganization
    .mockRejectedValueOnce({
      message: 'Bad request',
      data: { name: ['An organization with this name already exists.'] },
    })
    .mockResolvedValueOnce({
      ...alpha,
      id: 2,
      name: 'Gamma Freight',
      sponsor_count: 0,
      driver_count: 0,
    });
  render(<OrganizationsPanel />);

  fireEvent.click(await screen.findByRole('button', { name: 'Add organization' }));
  const dialog = screen.getByRole('dialog', { name: 'Add an organization' });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Add organization' }));
  expect(within(dialog).getByText('Enter the organization name.')).toBeInTheDocument();

  fireEvent.change(within(dialog).getByLabelText('Organization name'), {
    target: { value: 'Alpha Logistics' },
  });
  fireEvent.change(within(dialog).getByLabelText('Largest point change'), {
    target: { value: '500' },
  });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Add organization' }));
  expect(
    await within(dialog).findByText('An organization with this name already exists.'),
  ).toBeInTheDocument();
  expect(api.createAdminOrganization).toHaveBeenLastCalledWith({
    name: 'Alpha Logistics',
    points_per_dollar: 100,
    min_points_per_transaction: null,
    max_points_per_transaction: 500,
    contact_email: '',
    website: '',
  });

  fireEvent.change(within(dialog).getByLabelText('Organization name'), {
    target: { value: 'Gamma Freight' },
  });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Add organization' }));
  expect(await screen.findByText('Added Gamma Freight.')).toBeInTheDocument();
  expect(screen.getByText('Gamma Freight')).toBeInTheDocument();
});

test('edits only the changed settings', async () => {
  api.updateAdminOrganization.mockResolvedValue({ ...alpha, points_per_dollar: 250 });
  render(<OrganizationsPanel />);

  fireEvent.click(await screen.findByRole('button', { name: 'Edit Alpha Logistics' }));
  const dialog = screen.getByRole('dialog');
  fireEvent.change(within(dialog).getByLabelText('Points per dollar'), {
    target: { value: '250' },
  });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Save changes' }));

  await waitFor(() =>
    expect(api.updateAdminOrganization).toHaveBeenCalledWith(1, { points_per_dollar: 250 }),
  );
  expect(await screen.findByText('Saved Alpha Logistics.')).toBeInTheDocument();
});

test('deactivates after explaining the effects, then reactivates', async () => {
  api.updateAdminOrganization
    .mockResolvedValueOnce({ ...alpha, is_active: false })
    .mockResolvedValueOnce(alpha);
  render(<OrganizationsPanel />);

  fireEvent.click(await screen.findByRole('button', { name: 'Deactivate Alpha Logistics' }));
  const dialog = screen.getByRole('dialog', { name: 'Deactivate Alpha Logistics?' });
  expect(within(dialog).getByText(/can no longer sign in/)).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole('button', { name: 'Deactivate' }));

  expect(await screen.findByText('Alpha Logistics is deactivated.')).toBeInTheDocument();
  expect(api.updateAdminOrganization).toHaveBeenCalledWith(1, { is_active: false });
  expect(screen.getByText('Inactive')).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: 'Reactivate Alpha Logistics' }));
  expect(await screen.findByText('Alpha Logistics is active again.')).toBeInTheDocument();
});
