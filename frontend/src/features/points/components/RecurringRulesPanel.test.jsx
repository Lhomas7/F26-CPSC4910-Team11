import { fireEvent, render, screen, within } from '@testing-library/react';

import * as api from 'api';
import RecurringRulesPanel from './RecurringRulesPanel';

jest.mock('api');

const rule = {
  id: 3,
  points: 50,
  reason: 'Monthly safe driving',
  frequency: 'monthly',
  is_active: true,
  last_run_period: '2026-11',
};

afterEach(() => jest.clearAllMocks());

test('lists rules and pauses one', async () => {
  api.getPointRules.mockResolvedValue([rule]);
  api.updatePointRule.mockResolvedValue({ ...rule, is_active: false });
  render(<RecurringRulesPanel />);

  const item = await screen.findByRole('listitem');
  expect(within(item).getByText('Monthly safe driving')).toBeInTheDocument();
  expect(within(item).getByText('+50 pts')).toBeInTheDocument();
  expect(within(item).getByText(/Last ran 2026-11/)).toBeInTheDocument();

  fireEvent.click(within(item).getByRole('button', { name: 'Pause Monthly safe driving' }));

  expect(await screen.findByText('Paused “Monthly safe driving”.')).toBeInTheDocument();
  expect(api.updatePointRule).toHaveBeenCalledWith(3, { is_active: false });
  expect(within(item).getByText(/Paused/)).toBeInTheDocument();
});

test('validates and adds a deduction rule', async () => {
  api.getPointRules.mockResolvedValue([]);
  api.createPointRule.mockImplementation(async (values) => ({ id: 7, is_active: true, ...values }));
  render(<RecurringRulesPanel />);

  expect(await screen.findByText('No automatic awards yet.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Add' }));
  expect(screen.getByText(/Enter a whole number other than 0/)).toBeInTheDocument();
  expect(screen.getByText('Enter a reason drivers will see in their history.')).toBeInTheDocument();

  fireEvent.change(screen.getByLabelText('Points'), { target: { value: '-5' } });
  fireEvent.change(screen.getByLabelText('Reason'), { target: { value: ' Weekly   fee ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Add' }));

  expect(await screen.findByText('Added “Weekly fee”. It runs every month.')).toBeInTheDocument();
  expect(api.createPointRule).toHaveBeenCalledWith({
    points: -5,
    reason: 'Weekly fee',
    frequency: 'monthly',
  });
  expect(screen.getByText('-5 pts')).toBeInTheDocument();
});
