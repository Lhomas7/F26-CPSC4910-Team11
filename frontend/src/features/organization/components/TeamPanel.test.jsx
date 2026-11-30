import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import * as api from 'api';
import TeamPanel from './TeamPanel';

jest.mock('api', () => ({
  ...jest.requireActual('api/client'),
  getTeam: jest.fn(),
  setTeamMemberActive: jest.fn(),
  createTeamMember: jest.fn(),
  updateTeamMember: jest.fn(),
}));

const me = {
  id: 1,
  name: 'Dana Lead',
  first_name: 'Dana',
  last_name: 'Lead',
  username: 'dana',
  email: 'dana@alpha.test',
  is_active: true,
  is_self: true,
};
const mate = {
  id: 2,
  name: 'Sam Mate',
  first_name: 'Sam',
  last_name: 'Mate',
  username: 'sam',
  email: 'sam@alpha.test',
  is_active: true,
  is_self: false,
};

beforeEach(() => api.getTeam.mockResolvedValue([me, mate]));
afterEach(() => jest.clearAllMocks());

test('deactivates another sponsor with password confirmation and keeps their account in the team', async () => {
  api.setTeamMemberActive.mockResolvedValue({ ...mate, is_active: false });
  render(<TeamPanel />);

  expect(screen.queryByRole('button', { name: 'Deactivate Dana Lead' })).not.toBeInTheDocument();
  await userEvent.click(await screen.findByRole('button', { name: 'Deactivate Sam Mate' }));
  const dialog = screen.getByRole('dialog', { name: 'Deactivate Sam Mate?' });
  expect(within(dialog).getByText(/You can reactivate the account later/)).toBeInTheDocument();
  await userEvent.type(within(dialog).getByLabelText('Your current password'), 'secret');
  await userEvent.click(within(dialog).getByRole('button', { name: 'Deactivate account' }));

  expect(await screen.findByText('Sam Mate can no longer sign in.')).toBeInTheDocument();
  expect(api.setTeamMemberActive).toHaveBeenCalledWith(2, false, 'secret');
  expect(screen.getByText('Sam Mate')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Reactivate Sam Mate' })).toBeInTheDocument();
});

test('adds a teammate after checking the fields and the password', async () => {
  api.createTeamMember.mockResolvedValue({
    ...mate,
    id: 3,
    name: 'Riley New',
    first_name: 'Riley',
    last_name: 'New',
    email: 'riley@alpha.test',
  });
  render(<TeamPanel />);

  await userEvent.click(await screen.findByRole('button', { name: 'Add teammate' }));
  const dialog = screen.getByRole('dialog', { name: 'Add a teammate' });
  await userEvent.click(within(dialog).getByRole('button', { name: 'Add teammate' }));
  expect(within(dialog).getByText('Enter a first name.')).toBeInTheDocument();
  expect(within(dialog).getByText('Enter a valid email.')).toBeInTheDocument();
  expect(within(dialog).getByText('Enter your current password.')).toBeInTheDocument();

  await userEvent.type(within(dialog).getByLabelText('First name'), 'Riley');
  await userEvent.type(within(dialog).getByLabelText('Last name'), 'New');
  await userEvent.type(within(dialog).getByLabelText('Email'), ' riley@alpha.test ');
  await userEvent.type(within(dialog).getByLabelText('Your current password'), 'secret');
  await userEvent.click(within(dialog).getByRole('button', { name: 'Add teammate' }));

  expect(await screen.findByText(/Riley New was added/)).toBeInTheDocument();
  expect(api.createTeamMember).toHaveBeenCalledWith({
    first_name: 'Riley',
    last_name: 'New',
    email: 'riley@alpha.test',
    current_password: 'secret',
  });
  expect(screen.getByText('Riley New')).toBeInTheDocument();
});

test('shows a server error for an email already in use', async () => {
  api.createTeamMember.mockRejectedValue(
    new api.ApiError('Bad request', 400, {
      email: ['An account with this email address already exists.'],
    }),
  );
  render(<TeamPanel />);

  await userEvent.click(await screen.findByRole('button', { name: 'Add teammate' }));
  const dialog = screen.getByRole('dialog');
  await userEvent.type(within(dialog).getByLabelText('First name'), 'Riley');
  await userEvent.type(within(dialog).getByLabelText('Last name'), 'New');
  await userEvent.type(within(dialog).getByLabelText('Email'), 'sam@alpha.test');
  await userEvent.type(within(dialog).getByLabelText('Your current password'), 'secret');
  await userEvent.click(within(dialog).getByRole('button', { name: 'Add teammate' }));

  expect(
    await within(dialog).findByText('An account with this email address already exists.'),
  ).toBeInTheDocument();
});

test('edits a name without a password, and asks for one only when the email changes', async () => {
  api.updateTeamMember.mockResolvedValue({
    ...mate,
    first_name: 'Samantha',
    name: 'Samantha Mate',
  });
  render(<TeamPanel />);

  expect(await screen.findByText('This is you')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Edit Dana Lead' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Edit Sam Mate' }));
  const dialog = screen.getByRole('dialog', { name: 'Edit Sam Mate' });
  expect(within(dialog).queryByLabelText('Your current password')).not.toBeInTheDocument();

  await userEvent.type(within(dialog).getByLabelText('Email'), 'x');
  expect(within(dialog).getByLabelText('Your current password')).toBeInTheDocument();
  await userEvent.clear(within(dialog).getByLabelText('Email'));
  await userEvent.type(within(dialog).getByLabelText('Email'), 'sam@alpha.test');

  await userEvent.clear(within(dialog).getByLabelText('First name'));
  await userEvent.type(within(dialog).getByLabelText('First name'), 'Samantha');
  await userEvent.click(within(dialog).getByRole('button', { name: 'Save changes' }));

  await waitFor(() =>
    expect(api.updateTeamMember).toHaveBeenCalledWith(2, { first_name: 'Samantha' }),
  );
  expect(await screen.findByText('Saved Samantha Mate.')).toBeInTheDocument();
});
