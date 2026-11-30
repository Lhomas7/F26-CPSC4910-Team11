import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router-dom';

import { importProviderProduct, previewProviderProduct, searchProviderProducts } from 'api/catalog';
import { useAuth } from 'auth/AuthContext';
import ImportProductPage from './ImportProductPage';

jest.mock('api/catalog');
jest.mock('auth/AuthContext');

const preview = {
  provider: 'fake_store', external_product_id: '7', name: 'Travel Bag',
  description: 'Carry essentials', price_usd: '29.95', image_url: '',
  inventory_verified: false,
};

function Location() {
  const location = useLocation();
  return <output aria-label="Route">{location.pathname}</output>;
}

beforeEach(() => {
  useAuth.mockReturnValue({ user: { id: 1, username: 'sponsor', account_type: 'sponsor', company: 'First Freight' } });
  searchProviderProducts.mockReset();
  previewProviderProduct.mockReset();
  importProviderProduct.mockReset();
});

test('searches, previews, and imports one demo product', async () => {
  searchProviderProducts.mockResolvedValue([preview]);
  previewProviderProduct.mockResolvedValue(preview);
  importProviderProduct.mockResolvedValue({ ...preview, id: 12 });
  render(<MemoryRouter initialEntries={['/catalog/import']}><ImportProductPage /><Location /></MemoryRouter>);
  expect(screen.getByText(/stock and external ordering are not verified/i)).toBeInTheDocument();
  await screen.findByRole('heading', { name: '1 demo product' });
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'Travel' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  expect(await screen.findByRole('heading', { name: '1 matching product' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Preview Travel Bag' }));
  expect(await screen.findByRole('heading', { level: 2, name: 'Travel Bag' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Import into catalog' }));
  await waitFor(() => expect(screen.getByRole('status', { name: 'Route' })).toHaveTextContent('/catalog'));
  expect(importProviderProduct).toHaveBeenCalledWith(7);
});

test('duplicate import explains the conflict and preserves the preview', async () => {
  searchProviderProducts.mockResolvedValue([preview]);
  previewProviderProduct.mockResolvedValue(preview);
  importProviderProduct.mockRejectedValue(Object.assign(new Error('Conflict'), { status: 409 }));
  render(<MemoryRouter><ImportProductPage /></MemoryRouter>);
  await screen.findByRole('heading', { name: '1 demo product' });
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'Travel' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Preview Travel Bag' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Import into catalog' }));
  expect(await screen.findByText(/already in your catalog/i)).toBeInTheDocument();
  expect(screen.getByRole('heading', { level: 2, name: 'Travel Bag' })).toBeInTheDocument();
});

test('explains the general-audience rule and shows a refused preview', async () => {
  searchProviderProducts.mockResolvedValue([preview]);
  previewProviderProduct.mockRejectedValue(
    Object.assign(
      new Error('This product isn’t available because it may not suit a general audience.'),
      { status: 400 },
    ),
  );
  render(<MemoryRouter><ImportProductPage /></MemoryRouter>);
  expect(screen.getByText(/suitable for a general audience \(rated G or PG\)/)).toBeInTheDocument();
  await screen.findByRole('heading', { name: '1 demo product' });
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'Travel' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Preview Travel Bag' }));

  expect(await screen.findByText(/may not suit a general audience/)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Import into catalog' })).not.toBeInTheDocument();
});

test('shows every demo product on load and imports one without searching', async () => {
  const lamp = { ...preview, external_product_id: '8', name: 'Desk Lamp', price_usd: '15.00' };
  searchProviderProducts.mockResolvedValue([preview, lamp]);
  previewProviderProduct.mockResolvedValue(lamp);
  importProviderProduct.mockResolvedValue({ ...lamp, id: 13 });
  render(<MemoryRouter initialEntries={['/catalog/import']}><ImportProductPage /><Location /></MemoryRouter>);

  expect(await screen.findByRole('heading', { name: '2 demo products' })).toBeInTheDocument();
  expect(searchProviderProducts).toHaveBeenCalledWith('');
  const grid = screen.getByRole('list', { name: 'Fake Store demo products' });
  expect(within(grid).getAllByRole('listitem')).toHaveLength(2);
  expect(screen.getByText('$15.00')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Show all' })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: 'Preview Desk Lamp' }));
  expect(await screen.findByRole('heading', { level: 2, name: 'Desk Lamp' })).toBeInTheDocument();
  expect(previewProviderProduct).toHaveBeenCalledWith(8);
  fireEvent.click(screen.getByRole('button', { name: 'Import into catalog' }));
  await waitFor(() => expect(screen.getByRole('status', { name: 'Route' })).toHaveTextContent('/catalog'));
  expect(importProviderProduct).toHaveBeenCalledWith(8);
});

test('show all restores the full list after a search', async () => {
  const lamp = { ...preview, external_product_id: '8', name: 'Desk Lamp' };
  searchProviderProducts.mockResolvedValueOnce([preview, lamp]).mockResolvedValueOnce([lamp]).mockResolvedValueOnce([preview, lamp]);
  render(<MemoryRouter><ImportProductPage /></MemoryRouter>);
  await screen.findByRole('heading', { name: '2 demo products' });
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'lamp' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search' }));
  expect(await screen.findByRole('heading', { name: '1 matching product' })).toBeInTheDocument();
  expect(searchProviderProducts).toHaveBeenLastCalledWith('lamp');

  fireEvent.click(screen.getByRole('button', { name: 'Show all' }));
  expect(await screen.findByRole('heading', { name: '2 demo products' })).toBeInTheDocument();
  expect(searchProviderProducts).toHaveBeenLastCalledWith('');
  expect(screen.getByRole('searchbox')).toHaveValue('');
});

test('explains when the demo list cannot load', async () => {
  searchProviderProducts.mockRejectedValue(Object.assign(new Error(''), { status: 502 }));
  render(<MemoryRouter><ImportProductPage /></MemoryRouter>);
  expect(await screen.findByText('Demo products could not be loaded. Try again.')).toBeInTheDocument();
});
