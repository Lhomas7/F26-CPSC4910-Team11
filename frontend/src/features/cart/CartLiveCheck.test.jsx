import { act, renderHook } from '@testing-library/react';

import * as api from 'api';
import { CartProvider, liveCheckMessage, useCart } from './CartContext';

jest.mock('api');

const emptyCart = { results: [], item_count: 0, total_points: 0, point_balance: 750 };
const wrapper = ({ children }) => <CartProvider>{children}</CartProvider>;

beforeEach(() => {
  api.getCart.mockResolvedValue(emptyCart);
});
afterEach(() => jest.clearAllMocks());

test('describes what the live provider check found', () => {
  expect(liveCheckMessage(undefined)).toBe('');
  expect(liveCheckMessage({ price_changed: [], provider_stale: false })).toBe('');
  expect(liveCheckMessage({ price_changed: ['Travel Bag'], provider_stale: false })).toMatch(
    /price of Travel Bag changed/,
  );
  expect(liveCheckMessage({ price_changed: [], provider_stale: true })).toMatch(
    /could not be reached/,
  );
});

test('adding a reward whose price changed shows a notice until dismissed', async () => {
  api.addToCart.mockResolvedValue({
    ...emptyCart,
    item_count: 1,
    live_check: { price_changed: ['Travel Bag'], provider_stale: false },
  });
  const { result } = renderHook(() => useCart(), { wrapper });

  await act(async () => {
    await result.current.add(5);
  });
  expect(result.current.liveNotice).toMatch(/Travel Bag/);

  act(() => result.current.clearLiveNotice());
  expect(result.current.liveNotice).toBe('');
});

test('the review warns when the provider was unreachable', async () => {
  api.reviewCart.mockResolvedValue({
    ...emptyCart,
    review_token: 'token',
    live_check: { price_changed: [], provider_stale: true },
  });
  const { result } = renderHook(() => useCart(), { wrapper });

  await act(async () => {
    await result.current.beginReview();
  });

  expect(result.current.reviewNotice).toMatch(/last known price/);
});
