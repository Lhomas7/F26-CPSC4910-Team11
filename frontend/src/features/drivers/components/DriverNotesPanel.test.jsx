import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';

import * as api from 'api';
import { ApiError } from 'api/client';
import { useAuth } from 'auth/AuthContext';
import DriverNotesPanel from './DriverNotesPanel';

jest.mock('api');
jest.mock('auth/AuthContext');

const notes = [
  {
    id: 2,
    body: 'Ask about CDL renewal.\nDue in March.',
    author_name: 'Robin Lee',
    is_author: false,
    created_at: '2026-11-02T15:00:00Z',
  },
  {
    id: 1,
    body: 'Prefers early routes.',
    author_name: 'Pat Sponsor',
    is_author: true,
    created_at: '2026-11-01T15:00:00Z',
  },
];

beforeEach(() => {
  useAuth.mockReturnValue({ user: { account_type: 'sponsor' } });
  api.getDriverNotes.mockResolvedValue(notes);
});

afterEach(() => jest.clearAllMocks());

test('lists colleagues’ notes and only lets the author delete their own', async () => {
  render(<DriverNotesPanel driverId={7} driverName="Jamie Rivera" />);

  const list = await screen.findByRole('list', { name: 'Notes about Jamie Rivera' });
  const items = within(list).getAllByRole('listitem');
  expect(items).toHaveLength(2);
  expect(within(items[0]).getByText(/Robin Lee/)).toBeInTheDocument();
  expect(within(items[0]).queryByRole('button', { name: /Delete/ })).not.toBeInTheDocument();
  expect(within(items[1]).getByRole('button', { name: /Delete note/ })).toBeInTheDocument();
});

test('adds a note to the top of the list', async () => {
  api.addDriverNote.mockResolvedValue({
    id: 3,
    body: 'New context',
    author_name: 'Pat Sponsor',
    is_author: true,
    created_at: '2026-11-03T15:00:00Z',
  });
  render(<DriverNotesPanel driverId={7} driverName="Jamie Rivera" />);
  await screen.findByRole('list', { name: 'Notes about Jamie Rivera' });

  fireEvent.change(screen.getByLabelText('Add a note'), { target: { value: 'New context' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save note' }));

  await waitFor(() => expect(api.addDriverNote).toHaveBeenCalledWith(7, 'New context'));
  await screen.findByText('New context');
  const items = screen.getAllByRole('listitem');
  expect(items).toHaveLength(3);
  expect(within(items[0]).getByText('New context')).toBeInTheDocument();
  expect(screen.getByLabelText('Add a note')).toHaveValue('');
});

test('refuses a blank note and shows server validation errors', async () => {
  api.addDriverNote.mockRejectedValue(
    new ApiError('Bad request', 400, { body: ['Notes cannot contain control characters.'] }),
  );
  render(<DriverNotesPanel driverId={7} driverName="Jamie Rivera" />);
  await screen.findByRole('list', { name: 'Notes about Jamie Rivera' });

  fireEvent.click(screen.getByRole('button', { name: 'Save note' }));
  expect(screen.getByRole('alert')).toHaveTextContent('Write a note before saving.');
  expect(api.addDriverNote).not.toHaveBeenCalled();

  fireEvent.change(screen.getByLabelText('Add a note'), { target: { value: 'bad' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save note' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('control characters');
});

test('deletes the author’s note after confirming', async () => {
  api.deleteDriverNote.mockResolvedValue(null);
  render(<DriverNotesPanel driverId={7} driverName="Jamie Rivera" />);

  fireEvent.click(await screen.findByRole('button', { name: /Delete note/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Delete note' }));

  await waitFor(() => expect(api.deleteDriverNote).toHaveBeenCalledWith(7, 1));
  await waitFor(() => expect(screen.getAllByRole('listitem')).toHaveLength(1));
  expect(screen.queryByText('Prefers early routes.')).not.toBeInTheDocument();
});

test('an admin viewing as the sponsor can read notes but not write or delete', async () => {
  useAuth.mockReturnValue({ user: { account_type: 'sponsor', impersonation: { active: true } } });
  render(<DriverNotesPanel driverId={7} driverName="Jamie Rivera" />);

  await screen.findByRole('list', { name: 'Notes about Jamie Rivera' });
  expect(screen.queryByLabelText('Add a note')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /Delete/ })).not.toBeInTheDocument();
});
