import { fireEvent, render, screen, waitFor } from '@testing-library/react';

import * as api from 'api';
import SetPasswordPanel from './SetPasswordPanel';

jest.mock('api');

afterEach(() => jest.clearAllMocks());

const NEW_PASSWORD = 'BrandNewSecure44!';

function renderPanel() {
  render(
    <SetPasswordPanel userId="9" name="Jamie Rivera" username="jamie" email="j@example.com" />,
  );
  fireEvent.click(screen.getByRole('button', { name: 'Set a new password' }));
}

function fill({ password = NEW_PASSWORD, confirm = NEW_PASSWORD, own = 'MyOwnPassword1!' } = {}) {
  fireEvent.change(screen.getByLabelText('New password'), { target: { value: password } });
  fireEvent.change(screen.getByLabelText('Confirm new password'), { target: { value: confirm } });
  fireEvent.change(screen.getByLabelText('Your password'), { target: { value: own } });
  fireEvent.click(screen.getByRole('button', { name: 'Save new password' }));
}

test("sets another user's password after the admin confirms with their own", async () => {
  api.setUserPassword.mockResolvedValue({ detail: 'The password was changed.' });
  renderPanel();
  fill();

  await waitFor(() =>
    expect(api.setUserPassword).toHaveBeenCalledWith('9', {
      password: NEW_PASSWORD,
      password_confirm: NEW_PASSWORD,
      current_password: 'MyOwnPassword1!',
    }),
  );
  expect(await screen.findByRole('status')).toHaveTextContent('The password was changed.');
  expect(screen.queryByLabelText('New password')).not.toBeInTheDocument();
});

test('checks the new password and confirmation before calling the server', () => {
  renderPanel();
  fill({ confirm: 'SomethingElse99!', own: '' });

  expect(screen.getByText('Passwords do not match.')).toBeInTheDocument();
  expect(screen.getByText('Enter your own password to continue.')).toBeInTheDocument();
  expect(api.setUserPassword).not.toHaveBeenCalled();
});

test("shows the server's answer when the admin's own password is wrong", async () => {
  api.setUserPassword.mockRejectedValue({
    message: 'Invalid request.',
    data: { current_password: ['Incorrect password.'] },
  });
  renderPanel();
  fill();

  expect(await screen.findByText('Incorrect password.')).toBeInTheDocument();
  expect(screen.getByLabelText('Your password')).toHaveValue('');
});
