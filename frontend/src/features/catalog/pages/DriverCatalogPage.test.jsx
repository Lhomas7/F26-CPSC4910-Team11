import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom';

import { addToCart, checkout, getCart, removeFromCart, reviewCart } from 'api/cart';
import { getCatalog, getFeaturedCatalog } from 'api/catalog';
import { ApiError } from 'api/client';
import { useAuth } from 'auth/AuthContext';
import { CartProvider, useCart } from 'features/cart/CartContext';
import CatalogPage from './CatalogPage';

jest.mock('api/catalog');
jest.mock('api/cart');
jest.mock('auth/AuthContext');

const user = { id: 1, username: 'driver.one', account_type: 'driver', company: 'First Freight' };
const product = {
  id: 1,
  name: 'Travel Mug',
  description: 'A reusable mug.',
  image_url: '',
  price_usd: '24.95',
  point_cost: 2495,
  can_afford: true,
  is_available: true,
  updated_at: '2026-10-21T12:00:00Z',
};
const response = (overrides = {}) => ({
  count: 1,
  next: null,
  previous: null,
  results: [product],
  sponsor: { id: 1, name: 'First Freight' },
  point_balance: 3200,
  pricing: { status: 'configured', points_per_dollar: 100 },
  ...overrides,
});

function RouteTools() {
  const location = useLocation();
  const navigate = useNavigate();
  return (
    <>
      <output aria-label="Current location">
        {location.pathname}
        {location.search}
      </output>
      <button onClick={() => navigate(-1)}>Browser back</button>
      <button onClick={() => navigate('/catalog?page=2')}>Open page two</button>
    </>
  );
}

function renderPage(entry = '/catalog') {
  const ui = () => (
    <MemoryRouter
      initialEntries={[entry]}
      future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
    >
      <CatalogPage />
      <RouteTools />
    </MemoryRouter>
  );
  return { ...render(ui()), ui };
}

beforeEach(() => {
  useAuth.mockReturnValue({ user });
  getCatalog.mockReset();
  getFeaturedCatalog.mockReset();
});

test('loads real Driver catalog, balance, rate and points without Sponsor actions', async () => {
  getCatalog.mockResolvedValue(response());
  renderPage();
  expect(await screen.findByRole('heading', { name: product.name, level: 3 })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'Catalog', level: 1 })).toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'Rewards', level: 2 })).toBeInTheDocument();
  expect(screen.getByText('First Freight’s reward catalog')).toBeInTheDocument();
  expect(
    within(screen.getByRole('region', { name: 'Your point balance' })).getByText('3,200'),
  ).toBeInTheDocument();
  expect(screen.getByText('Catalog rate: 100 points per $1')).toBeInTheDocument();
  expect(screen.getByText('2,495 points')).toBeInTheDocument();
  expect(screen.getByText('Within your balance')).toBeInTheDocument();
  expect(screen.queryByText('$24.95')).not.toBeInTheDocument();
  expect(screen.queryByText(/Updated/)).not.toBeInTheDocument();
  expect(
    screen.queryByRole('button', { name: /Mark |Add |Redeem|Buy|Checkout/ }),
  ).not.toBeInTheDocument();
  expect(screen.queryByRole('link', { name: /Add product/ })).not.toBeInTheDocument();
  expect(screen.getByText(/Add rewards to your cart/)).toBeInTheDocument();
  expect(getCatalog).toHaveBeenCalledWith(1);
});

test('loading hides balance and does not invent empty rewards', () => {
  getCatalog.mockReturnValue(new Promise(() => {}));
  renderPage();
  expect(screen.getByRole('status', { name: 'Loading catalog' })).toBeInTheDocument();
  expect(screen.queryByRole('region', { name: 'Your point balance' })).not.toBeInTheDocument();
  expect(screen.queryByText('No rewards yet')).not.toBeInTheDocument();
});

test('empty catalog is successful and preserves organization and zero balance', async () => {
  getCatalog.mockResolvedValue(response({ results: [], count: 0, point_balance: 0 }));
  renderPage();
  expect(await screen.findByRole('heading', { name: 'No rewards yet' })).toBeInTheDocument();
  expect(screen.getByText('0 rewards')).toBeInTheDocument();
  expect(
    within(screen.getByRole('region', { name: 'Your point balance' })).getByText('0'),
  ).toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});

test('unconfigured pricing uses one neutral notice and no affordability verdict', async () => {
  getCatalog.mockResolvedValue(
    response({
      pricing: { status: 'unconfigured', points_per_dollar: null },
      results: [{ ...product, point_cost: null, can_afford: null }],
    }),
  );
  renderPage();
  await screen.findByRole('heading', { name: product.name });
  expect(screen.getByText('Point cost: Not configured')).toBeInTheDocument();
  expect(screen.getAllByText(/Point pricing is not configured/)).toHaveLength(2);
  expect(screen.queryByText(/Within your balance|Need .* more/)).not.toBeInTheDocument();
});

test('initial error can be retried without masquerading as an empty catalog', async () => {
  getCatalog.mockRejectedValueOnce(new Error('Connection lost')).mockResolvedValueOnce(response());
  renderPage();
  expect(await screen.findByRole('alert')).toHaveTextContent('Connection lost');
  expect(screen.queryByRole('region', { name: 'Your point balance' })).not.toBeInTheDocument();
  expect(screen.queryByText('No rewards yet')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  expect(await screen.findByRole('heading', { name: product.name })).toBeInTheDocument();
});

test('refresh failure retains only same-account data with stale balance feedback, then clears on success', async () => {
  getCatalog
    .mockResolvedValueOnce(response())
    .mockRejectedValueOnce(new Error('Offline'))
    .mockResolvedValueOnce(response({ point_balance: 4000 }));
  renderPage();
  await screen.findByRole('heading', { name: product.name });
  fireEvent.click(screen.getByRole('button', { name: 'Refresh catalog' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('may be out of date');
  expect(screen.getByRole('heading', { name: product.name })).toBeInTheDocument();
  expect(screen.getByText('May be out of date')).toBeInTheDocument();
  expect(screen.getByText('3,200')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  expect(await screen.findByText('4,000')).toBeInTheDocument();
  expect(screen.queryByText('May be out of date')).not.toBeInTheDocument();
});

test.each([
  ['driver_not_approved', 'Your approval is pending'],
  ['sponsor_required', 'No sponsor linked'],
])('access code %s shows guidance instead of an empty catalog', async (code, title) => {
  getCatalog.mockRejectedValue(new ApiError('Denied', 403, { code }));
  renderPage();
  expect(await screen.findByRole('heading', { name: title })).toBeInTheDocument();
  expect(screen.getAllByRole('link')).toHaveLength(1);
  expect(screen.getByRole('link', { name: 'Return home' })).toHaveAttribute('href', '/');
  expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  expect(screen.queryByRole('region', { name: 'Your point balance' })).not.toBeInTheDocument();
});

test.each([401, 403, 409])(
  'denial %s clears balance/products and never revives them on query changes',
  async (status) => {
    getCatalog
      .mockResolvedValueOnce(response())
      .mockRejectedValueOnce(new ApiError('Session unavailable', status))
      .mockReturnValue(new Promise(() => {}));
    renderPage();
    await screen.findByRole('heading', { name: product.name });
    fireEvent.click(screen.getByRole('button', { name: 'Refresh catalog' }));
    await screen.findByRole('heading', { name: 'Catalog access is unavailable' });
    expect(screen.queryByRole('heading', { name: product.name })).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Your point balance' })).not.toBeInTheDocument();
    expect(screen.queryByText('First Freight’s reward catalog')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Open page two' }));
    expect(screen.queryByText('3,200')).not.toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Catalog access is unavailable' }),
    ).toBeInTheDocument();
  },
);

test('pagination uses the URL, labels previous content while loading, and supports Back', async () => {
  let finish;
  getCatalog
    .mockResolvedValueOnce(response({ count: 26, next: 'https://example.test/?page=2' }))
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    )
    .mockResolvedValueOnce(response({ count: 26, next: '?page=2' }));
  renderPage();
  await screen.findByRole('heading', { name: product.name });
  fireEvent.click(screen.getByRole('button', { name: 'Next' }));
  expect(screen.getByText('Page 1 of 2')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
  expect(screen.getByText('May be out of date')).toBeInTheDocument();
  await act(async () =>
    finish(
      response({
        count: 26,
        previous: '?page=1',
        results: [{ ...product, id: 2, name: 'Jacket' }],
      }),
    ),
  );
  expect(screen.getByLabelText('Current location')).toHaveTextContent('/catalog?page=2');
  expect(screen.getByText('Page 2 of 2')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Browser back' }));
  expect(await screen.findByRole('heading', { name: product.name })).toBeInTheDocument();
});

test('out-of-range page recovers once to page one without following response URLs', async () => {
  getCatalog
    .mockRejectedValueOnce(new ApiError('Invalid page', 404))
    .mockResolvedValueOnce(response());
  renderPage('/catalog?page=99');
  await screen.findByRole('heading', { name: product.name });
  await waitFor(() =>
    expect(screen.getByLabelText('Current location')).toHaveTextContent(/^\/catalog$/),
  );
  expect(screen.getByText(/Showing page 1/)).toBeInTheDocument();
  expect(getCatalog.mock.calls.map(([page]) => page)).toEqual([99, 1]);
});

test('failed recovery is a real error without a loop', async () => {
  getCatalog.mockRejectedValue(new ApiError('Not found', 404));
  renderPage('/catalog?page=99');
  expect(await screen.findByRole('alert')).toHaveTextContent('Not found');
  expect(getCatalog.mock.calls.map(([page]) => page)).toEqual([99, 1]);
});

test.each(['-1', '1.5', '0', 'banana', '9007199254740992'])(
  'normalizes invalid page %s',
  async (value) => {
    getCatalog.mockResolvedValue(response());
    renderPage(`/catalog?page=${value}`);
    await screen.findByRole('heading', { name: product.name });
    expect(screen.getByLabelText('Current location')).toHaveTextContent(/^\/catalog$/);
    expect(getCatalog.mock.calls.every(([page]) => page === 1)).toBe(true);
  },
);

test.each([
  { id: 2, username: 'driver.two' },
  { company: 'Other Freight' },
  { impersonation: { active: true, admin: { id: 8 }, expires_at: '2026-10-21T20:00:00Z' } },
])(
  'identity change clears both balance and cards and ignores late responses: %j',
  async (changed) => {
    let oldRequest;
    let newRequest;
    getCatalog
      .mockResolvedValueOnce(response())
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            oldRequest = resolve;
          }),
      )
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            newRequest = resolve;
          }),
      );
    const { rerender, ui } = renderPage();
    await screen.findByRole('heading', { name: product.name });
    fireEvent.click(screen.getByRole('button', { name: 'Refresh catalog' }));
    useAuth.mockReturnValue({ user: { ...user, ...changed } });
    rerender(ui());
    expect(screen.queryByText('3,200')).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: product.name })).not.toBeInTheDocument();
    await act(async () => oldRequest(response()));
    expect(screen.queryByText('3,200')).not.toBeInTheDocument();
    await act(async () =>
      newRequest(
        response({ point_balance: 9000, results: [{ ...product, id: 2, name: 'New reward' }] }),
      ),
    );
    expect(screen.getByText('9,000')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'New reward' })).toBeInTheDocument();
  },
);

test('malformed individual cost stays unknown without gray styling', async () => {
  getCatalog.mockResolvedValue(response({ results: [{ ...product, point_cost: null }] }));
  renderPage();
  expect(await screen.findByText(/We can’t confirm this cost/)).toBeInTheDocument();
  expect(screen.getByRole('listitem')).not.toHaveClass('is-unaffordable');
});

test('long organization names retain full accessible text and a title in the constrained subtitle', async () => {
  const name = 'VeryLongOrganizationName'.repeat(8);
  getCatalog.mockResolvedValue(response({ sponsor: { id: 1, name } }));
  renderPage();
  const subtitle = await screen.findByText(`${name}’s reward catalog`);
  expect(subtitle).toHaveClass('catalog-header-subtitle');
  expect(subtitle).toHaveAttribute('title', `${name}’s reward catalog`);
});

test('all four availability/affordability combinations remain independently represented on the page', async () => {
  const rows = [true, false].flatMap((available, i) =>
    [true, false].map((affordable, j) => ({
      ...product,
      id: i * 2 + j + 1,
      name: `Reward ${i}-${j}`,
      is_available: available,
      point_cost: affordable ? 2495 : 4900,
      can_afford: affordable,
    })),
  );
  getCatalog.mockResolvedValue(response({ count: 4, results: rows }));
  renderPage();
  await screen.findByRole('heading', { name: 'Reward 0-0' });
  const cards = within(screen.getByRole('list', { name: 'Rewards' })).getAllByRole('listitem');
  rows.forEach((row, i) => {
    expect(
      within(cards[i]).getByText(row.is_available ? 'Available' : 'Unavailable'),
    ).toBeInTheDocument();
    expect(
      within(cards[i]).getByText(row.can_afford ? 'Within your balance' : 'Need 1,700 more points'),
    ).toBeInTheDocument();
    expect(cards[i].classList.contains('is-unaffordable')).toBe(!row.can_afford);
  });
});

const cartWith = (products) => ({
  results: products.map((p) => ({ id: p.id, product: p, added_at: '2026-11-05T12:00:00Z' })),
  item_count: products.length,
  total_points: products.reduce((sum, p) => sum + p.point_cost, 0),
  point_balance: 3200,
});

function CheckoutTrigger() {
  const cart = useCart();
  return (
    <button
      data-testid="cart-checkout"
      type="button"
      onClick={cart.review ? cart.checkout : cart.beginReview}
    >
      {cart.review ? 'Confirm buy' : 'Review buy'}
    </button>
  );
}

function renderWithCart(props = {}) {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <CartProvider {...props}>
        <CatalogPage />
        <CheckoutTrigger />
      </CartProvider>
    </MemoryRouter>,
  );
}

describe('cart actions', () => {
  beforeEach(() => {
    getCart.mockReset().mockResolvedValue(cartWith([]));
    addToCart.mockReset();
    removeFromCart.mockReset();
    checkout.mockReset();
    reviewCart.mockImplementation(async () => ({
      ...(await getCart()),
      review_token: 'test-token',
    }));
  });

  test('a driver adds a reward to the cart and removes it again', async () => {
    getCatalog.mockResolvedValue(response());
    addToCart.mockResolvedValue(cartWith([product]));
    removeFromCart.mockResolvedValue(cartWith([]));
    renderWithCart();

    fireEvent.click(await screen.findByRole('button', { name: 'Add Travel Mug to cart' }));
    expect(addToCart).toHaveBeenCalledWith(product.id);
    expect(await screen.findByText('In cart')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Remove Travel Mug from cart' }));
    expect(removeFromCart).toHaveBeenCalledWith(product.id);
    expect(await screen.findByRole('button', { name: 'Add Travel Mug to cart' })).toBeEnabled();
  });

  test('rewards already in the cart start as In cart', async () => {
    getCatalog.mockResolvedValue(response({ results: [{ ...product, in_cart: true }] }));
    getCart.mockReturnValue(new Promise(() => {}));
    renderWithCart();
    expect(await screen.findByText('In cart')).toBeInTheDocument();
  });

  test('unavailable rewards cannot be added', async () => {
    getCatalog.mockResolvedValue(response({ results: [{ ...product, is_available: false }] }));
    renderWithCart();
    expect(await screen.findByRole('button', { name: 'Add Travel Mug to cart' })).toBeDisabled();
  });

  test('the catalog reloads its balance after a purchase', async () => {
    getCatalog
      .mockResolvedValueOnce(response({ results: [{ ...product, in_cart: true }] }))
      .mockResolvedValue(response({ point_balance: 705 }));
    getCart.mockResolvedValue(cartWith([product]));
    checkout.mockResolvedValue({
      ...cartWith([]),
      purchase: { items: ['Travel Mug'], points_spent: 2495, point_balance: 705 },
    });
    renderWithCart();
    await screen.findByText('In cart');
    fireEvent.click(screen.getByTestId('cart-checkout'));
    fireEvent.click(await screen.findByRole('button', { name: 'Confirm buy' }));
    expect(
      await within(screen.getByRole('region', { name: 'Your point balance' })).findByText('705'),
    ).toBeInTheDocument();
    expect(getCatalog).toHaveBeenCalledTimes(2);
  });

  test('View-As cannot change the cart', async () => {
    getCatalog.mockResolvedValue(response());
    renderWithCart({ viewingAs: true });
    expect(await screen.findByRole('button', { name: 'Add Travel Mug to cart' })).toBeDisabled();
  });
});

test('drivers search their sponsor\u2019s rewards by name and the term stays in the URL', async () => {
  getCatalog.mockImplementation(async (page, { q } = {}) =>
    q
      ? response({ results: [{ ...product, id: 2, name: 'Insulated Mug' }], count: 1 })
      : response({ count: 30, next: 'https://example.test/?page=3' }),
  );
  renderPage('/catalog?page=2');
  await screen.findByRole('heading', { name: product.name });

  fireEvent.change(screen.getByRole('searchbox', { name: 'Search rewards' }), {
    target: { value: 'mug' },
  });

  expect(await screen.findByRole('heading', { name: 'Insulated Mug' })).toBeInTheDocument();
  expect(getCatalog).toHaveBeenLastCalledWith(1, { q: 'mug' });
  expect(screen.getByLabelText('Current location')).toHaveTextContent('/catalog?q=mug');
  expect(screen.getByText('1 reward matching “mug”')).toBeInTheDocument();
  // The balance stays visible while searching.
  expect(screen.getByRole('region', { name: 'Your point balance' })).toBeInTheDocument();
});

test('a driver search with no matches offers to clear it instead of claiming no rewards', async () => {
  getCatalog.mockImplementation(async (page, { q } = {}) =>
    q ? response({ results: [], count: 0 }) : response(),
  );
  renderPage('/catalog?q=zzz');

  expect(await screen.findByText('No rewards match “zzz”')).toBeInTheDocument();
  expect(screen.queryByText('No rewards yet')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Clear search' }));

  expect(await screen.findByRole('heading', { name: product.name })).toBeInTheDocument();
  expect(screen.getByLabelText('Current location')).toHaveTextContent(/^\/catalog$/);
});

test('drivers can show only rewards that are in stock', async () => {
  const outOfStock = { ...product, id: 3, name: 'Insulated Mug', is_available: false };
  getCatalog.mockImplementation(async (page, filters = {}) =>
    filters.availability === 'available'
      ? response()
      : response({ results: [product, outOfStock], count: 2 }),
  );
  renderPage();
  expect(await screen.findByRole('heading', { name: 'Insulated Mug' })).toBeInTheDocument();

  fireEvent.click(
    within(screen.getByRole('group', { name: 'Filter by availability' })).getByRole('button', {
      name: 'Available',
    }),
  );

  await waitFor(() =>
    expect(screen.queryByRole('heading', { name: 'Insulated Mug' })).not.toBeInTheDocument(),
  );
  expect(getCatalog).toHaveBeenLastCalledWith(1, { availability: 'available' });
  expect(screen.getByText('1 available reward')).toBeInTheDocument();
});

test("shows the sponsor's featured rewards above the full catalog on page one", async () => {
  const jacket = { ...product, id: 2, name: 'Safety Jacket', is_featured: true };
  getCatalog.mockResolvedValue(response({ results: [product, jacket], count: 2 }));
  getFeaturedCatalog.mockResolvedValue(response({ results: [jacket], count: 1 }));
  renderPage();

  const section = await screen.findByRole('region', { name: 'Featured rewards' });
  expect(within(section).getByRole('heading', { name: 'Safety Jacket' })).toBeInTheDocument();
  expect(within(section).queryByRole('heading', { name: 'Travel Mug' })).not.toBeInTheDocument();
  expect(within(section).getByText('Featured')).toBeInTheDocument();
  expect(getFeaturedCatalog).toHaveBeenCalledTimes(1);
});

test('hides the featured section while searching', async () => {
  const jacket = { ...product, id: 2, name: 'Safety Jacket', is_featured: true };
  getCatalog.mockResolvedValue(response());
  getFeaturedCatalog.mockResolvedValue(response({ results: [jacket], count: 1 }));
  renderPage('/catalog?q=mug');

  expect(await screen.findByRole('heading', { name: product.name, level: 3 })).toBeInTheDocument();
  expect(screen.queryByRole('region', { name: 'Featured rewards' })).not.toBeInTheDocument();
});
