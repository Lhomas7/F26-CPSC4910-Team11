import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';

import DeleteAccountPanel from './DeleteAccountPanel';

function confirmWith(password) {
  fireEvent.click(screen.getByRole('button', { name: 'Delete account' }));
  const dialog = screen.getByRole('dialog');
  fireEvent.change(within(dialog).getByLabelText('Your current password'), {
    target: { value: password },
  });
  fireEvent.click(within(dialog).getByRole('button', { name: 'Delete account' }));
  return dialog;
}

test('asks for the admin password before deleting', async () => {
  const onDelete = jest.fn().mockResolvedValue();
  render(<DeleteAccountPanel name="Jamie Rivera" onDelete={onDelete} />);

  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  confirmWith('AdminPassword123!');

  await waitFor(() => expect(onDelete).toHaveBeenCalledWith('AdminPassword123!'));
});

test('keeps the dialog open and shows a wrong password error', async () => {
  const error = Object.assign(new Error('Bad request'), {
    data: { current_password: ['Incorrect password.'] },
  });
  const onDelete = jest.fn().mockRejectedValue(error);
  render(<DeleteAccountPanel name="Jamie Rivera" onDelete={onDelete} />);

  const dialog = confirmWith('WrongPassword1!');

  expect(await within(dialog).findByRole('alert')).toHaveTextContent('Incorrect password.');
  expect(screen.getByRole('dialog')).toBeInTheDocument();
});

test('cancel closes the dialog without deleting', () => {
  const onDelete = jest.fn();
  render(<DeleteAccountPanel name="Jamie Rivera" onDelete={onDelete} />);

  fireEvent.click(screen.getByRole('button', { name: 'Delete account' }));
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel' }));

  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(onDelete).not.toHaveBeenCalled();
});
