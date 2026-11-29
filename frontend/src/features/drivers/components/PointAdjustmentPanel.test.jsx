import { fireEvent, render, screen, waitFor } from '@testing-library/react';

import * as api from 'api';
import PointAdjustmentPanel from './PointAdjustmentPanel';

jest.mock('api');

beforeEach(() => {
  // Saved reasons stay unloaded unless a test opts in, so they never update late.
  api.getBehaviors.mockReturnValue(new Promise(() => {}));
});
afterEach(() => jest.clearAllMocks());

test('awards points with a normalized required reason', async () => {
  const onAdjusted = jest.fn();
  api.adjustDriverPoints.mockResolvedValue({ balance: 125, transaction: { id: 1 } });
  render(
    <PointAdjustmentPanel
      driverId={7}
      driverName="Jamie Rivera"
      balance={25}
      onAdjusted={onAdjusted}
    />,
  );

  fireEvent.change(screen.getByLabelText('Points'), { target: { value: '100' } });
  fireEvent.change(screen.getByLabelText('Reason'), {
    target: { value: '  Excellent   safety record  ' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Review award' }));
  expect(screen.getByRole('alertdialog')).toHaveTextContent(
    'Award 100 points to Jamie Rivera? Their balance will go from 25 to 125 points.',
  );
  expect(api.adjustDriverPoints).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm award' }));

  await waitFor(() =>
    expect(api.adjustDriverPoints).toHaveBeenCalledWith(7, 100, 'Excellent safety record'),
  );
  expect(onAdjusted).toHaveBeenCalledWith(125);
  expect(await screen.findByRole('status')).toHaveTextContent(
    "100 points awarded. Jamie Rivera's balance is now 125 points.",
  );
});

test('requires an amount and reason before submitting', () => {
  render(
    <PointAdjustmentPanel
      driverId={7}
      driverName="Jamie Rivera"
      balance={25}
      onAdjusted={jest.fn()}
    />,
  );

  fireEvent.click(screen.getByRole('button', { name: 'Review award' }));

  expect(screen.getByText('Enter a whole number greater than zero.')).toBeInTheDocument();
  expect(screen.getByText('Enter a reason for this adjustment.')).toBeInTheDocument();
  expect(screen.getByRole('alert')).toHaveTextContent(
    'Nothing was saved. Fix the highlighted fields and try again.',
  );
  expect(api.adjustDriverPoints).not.toHaveBeenCalled();
});

test('requires explicit confirmation before deducting points', async () => {
  const onAdjusted = jest.fn();
  api.adjustDriverPoints.mockResolvedValue({ balance: 30, transaction: { id: 2 } });
  render(
    <PointAdjustmentPanel
      driverId={7}
      driverName="Jamie Rivera"
      balance={50}
      onAdjusted={onAdjusted}
    />,
  );

  fireEvent.click(screen.getByRole('button', { name: 'Deduct' }));
  fireEvent.change(screen.getByLabelText('Points'), { target: { value: '20' } });
  fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Documented violation' } });
  fireEvent.click(screen.getByRole('button', { name: 'Review deduction' }));

  expect(screen.getByRole('alertdialog')).toHaveTextContent(
    'Deduct 20 points from Jamie Rivera? Their balance will go from 50 to 30 points.',
  );
  expect(api.adjustDriverPoints).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm deduction' }));

  await waitFor(() =>
    expect(api.adjustDriverPoints).toHaveBeenCalledWith(7, -20, 'Documented violation'),
  );
  expect(onAdjusted).toHaveBeenCalledWith(30);
});

test('prevents a deduction larger than the displayed balance', () => {
  render(
    <PointAdjustmentPanel
      driverId={7}
      driverName="Jamie Rivera"
      balance={25}
      onAdjusted={jest.fn()}
    />,
  );
  fireEvent.click(screen.getByRole('button', { name: 'Deduct' }));
  fireEvent.change(screen.getByLabelText('Points'), { target: { value: '26' } });
  fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Adjustment' } });
  fireEvent.click(screen.getByRole('button', { name: 'Review deduction' }));

  expect(screen.getByText('This driver only has 25 points available.')).toBeInTheDocument();
  expect(api.adjustDriverPoints).not.toHaveBeenCalled();
});

test('shows field feedback returned by the server', async () => {
  api.adjustDriverPoints.mockRejectedValue({
    message: 'Invalid request.',
    data: { point_change: ['This deduction exceeds the current balance.'] },
  });
  render(
    <PointAdjustmentPanel
      driverId={7}
      driverName="Jamie Rivera"
      balance={50}
      onAdjusted={jest.fn()}
    />,
  );
  fireEvent.change(screen.getByLabelText('Points'), { target: { value: '10' } });
  fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Adjustment' } });
  fireEvent.click(screen.getByRole('button', { name: 'Review award' }));
  fireEvent.click(screen.getByRole('button', { name: 'Confirm award' }));

  expect(
    await screen.findByText('This deduction exceeds the current balance.'),
  ).toBeInTheDocument();
});

test("holds an award inside the organization's per-transaction limits", () => {
  render(
    <PointAdjustmentPanel
      driverId={7}
      driverName="Jamie Rivera"
      balance={25}
      limits={{ min: 10, max: 200 }}
      onAdjusted={jest.fn()}
    />,
  );
  expect(screen.getByText('Enter a whole number from 10 to 200.')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Adjustment' } });

  fireEvent.change(screen.getByLabelText('Points'), { target: { value: '5' } });
  fireEvent.click(screen.getByRole('button', { name: 'Review award' }));
  expect(
    screen.getByText('Your organization requires at least 10 points per change.'),
  ).toBeInTheDocument();

  fireEvent.change(screen.getByLabelText('Points'), { target: { value: '201' } });
  fireEvent.click(screen.getByRole('button', { name: 'Review award' }));
  expect(screen.getByText('Enter 200 points or fewer.')).toBeInTheDocument();
  expect(api.adjustDriverPoints).not.toHaveBeenCalled();
});

test('going back from the review step saves nothing and keeps the entry', () => {
  render(
    <PointAdjustmentPanel
      driverId={7}
      driverName="Jamie Rivera"
      balance={25}
      onAdjusted={jest.fn()}
    />,
  );
  fireEvent.change(screen.getByLabelText('Points'), { target: { value: '15' } });
  fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Safe week' } });
  fireEvent.click(screen.getByRole('button', { name: 'Review award' }));

  expect(screen.getByRole('alertdialog')).toHaveFocus();
  fireEvent.click(screen.getByRole('button', { name: 'Go back' }));

  expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Points')).toHaveValue('15');
  expect(api.adjustDriverPoints).not.toHaveBeenCalled();
});

describe('saved reasons', () => {
  const behaviors = [
    { id: 1, kind: 'good', description: 'Clean roadside inspection', point_value: 50 },
    { id: 2, kind: 'bad', description: 'Hard braking', point_value: 10 },
  ];

  test('fills the reason and points from a saved behavior for the chosen type', async () => {
    api.getBehaviors.mockResolvedValue(behaviors);
    api.adjustDriverPoints.mockResolvedValue({ balance: 15, transaction: { id: 2 } });
    render(
      <PointAdjustmentPanel driverId={7} driverName="Jamie" balance={25} onAdjusted={jest.fn()} />,
    );

    const award = await screen.findByRole('button', { name: /Use “Clean roadside inspection”/ });
    expect(screen.queryByRole('button', { name: /Hard braking/ })).not.toBeInTheDocument();
    fireEvent.click(award);
    expect(screen.getByLabelText('Reason')).toHaveValue('Clean roadside inspection');
    expect(screen.getByLabelText('Points')).toHaveValue('50');

    fireEvent.click(screen.getByRole('button', { name: 'Deduct' }));
    fireEvent.click(screen.getByRole('button', { name: /Use “Hard braking”/ }));
    expect(screen.getByLabelText('Reason')).toHaveValue('Hard braking');
    expect(screen.getByLabelText('Points')).toHaveValue('10');

    fireEvent.click(screen.getByRole('button', { name: 'Review deduction' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirm deduction' }));
    await waitFor(() =>
      expect(api.adjustDriverPoints).toHaveBeenCalledWith(7, -10, 'Hard braking'),
    );
  });

  test('shows nothing when no reasons are saved or they fail to load', async () => {
    api.getBehaviors.mockRejectedValue(new Error('offline'));
    render(<PointAdjustmentPanel driverId={7} balance={25} onAdjusted={jest.fn()} />);

    await waitFor(() => expect(api.getBehaviors).toHaveBeenCalled());
    expect(screen.queryByRole('group', { name: 'Saved reasons' })).not.toBeInTheDocument();
  });
});
