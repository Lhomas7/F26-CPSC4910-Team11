import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import * as api from 'api';
import InvoicePage from './InvoicePage';

jest.mock('api');

const invoice = {
  sponsor: { id: 1, name: 'Alpha Logistics' },
  start_date: '2026-11-01',
  end_date: '2026-11-30',
  sale_count: 3,
  total_usd: '82.45',
  fee_rate_percent: '1.00',
  total_fee_usd: '0.8245',
  drivers: [
    {
      driver: { id: 8, name: 'Alice Driver', username: 'alice.driver' },
      sale_count: 2,
      subtotal_usd: '64.95',
      fee_usd: '0.6495',
      items: [
        {
          reference: 'ALICE-1',
          completed_at: '2026-11-03T14:00:00Z',
          product_name: 'Travel Mug',
          unit_price_usd: '10.00',
          quantity: 2,
          line_total_usd: '20.00',
        },
        {
          reference: 'ALICE-2',
          completed_at: '2026-11-18T14:00:00Z',
          product_name: 'Safety Jacket',
          unit_price_usd: '44.95',
          quantity: 1,
          line_total_usd: '44.95',
        },
      ],
    },
    {
      driver: { id: 9, name: 'Bob Driver', username: 'bob.driver' },
      sale_count: 1,
      subtotal_usd: '17.50',
      fee_usd: '0.1750',
      items: [
        {
          reference: 'BOB-1',
          completed_at: '2026-11-20T14:00:00Z',
          product_name: 'Road Atlas',
          unit_price_usd: '17.50',
          quantity: 1,
          line_total_usd: '17.50',
        },
      ],
    },
  ],
};

function renderPage() {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <InvoicePage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  api.getSalesReportOptions.mockResolvedValue({
    sponsors: [{ id: 1, name: 'Alpha Logistics' }],
    drivers: [],
  });
  api.getInvoice.mockResolvedValue(invoice);
});

afterEach(() => jest.clearAllMocks());

async function build() {
  fireEvent.click(await screen.findByRole('button', { name: 'Sponsor organization' }));
  fireEvent.click(screen.getByRole('option', { name: 'Alpha Logistics' }));
  fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-11-01' } });
  fireEvent.change(screen.getByLabelText('Through'), { target: { value: '2026-11-30' } });
  fireEvent.click(screen.getByRole('button', { name: 'Build invoice' }));
}

test('a sponsor must be chosen before building an invoice', async () => {
  renderPage();
  expect(await screen.findByRole('button', { name: 'Build invoice' })).toBeDisabled();
});

test('shows each driver’s items, prices, and subtotal', async () => {
  renderPage();
  await build();

  expect(
    await screen.findByRole('heading', { name: 'Invoice: Alpha Logistics' }),
  ).toBeInTheDocument();
  expect(api.getInvoice).toHaveBeenCalledWith({
    sponsorId: '1',
    startDate: '2026-11-01',
    endDate: '2026-11-30',
  });
  const alice = screen.getByRole('region', { name: /Alice Driver/ });
  expect(within(alice).getByText('Travel Mug')).toBeInTheDocument();
  expect(within(alice).getByText('$20.00')).toBeInTheDocument();
  expect(within(alice).getByText('$64.95')).toBeInTheDocument();
  expect(within(alice).getByText(/Fee \(1%\)/)).toBeInTheDocument();
  expect(within(alice).getByText('$0.6495')).toBeInTheDocument();
  const bob = screen.getByRole('region', { name: /Bob Driver/ });
  expect(within(bob).getByText('Road Atlas')).toBeInTheDocument();
  expect(within(bob).getByText('$0.1750')).toBeInTheDocument();
  const summary = screen.getByRole('group', { name: 'Invoice summary' });
  expect(within(summary).getByText('$82.45')).toBeInTheDocument();
  expect(within(summary).getByText('1%')).toBeInTheDocument();
  expect(within(summary).getByText('$0.8245')).toBeInTheDocument();
  expect(screen.getByText('Total fee due (1%)')).toBeInTheDocument();
  expect(screen.getByText(/Nov 1, 2026 – Nov 30, 2026 · 3 sales/)).toBeInTheDocument();
});

test('downloads the invoice that is shown', async () => {
  api.downloadInvoice.mockRejectedValue(new Error('Download failed'));
  renderPage();
  await build();
  fireEvent.click(await screen.findByRole('button', { name: 'Download PDF' }));

  expect(await screen.findByRole('alert')).toHaveTextContent('Download failed');
  expect(api.downloadInvoice).toHaveBeenCalledWith(
    { sponsorId: '1', startDate: '2026-11-01', endDate: '2026-11-30' },
    'pdf',
  );
});

test('an empty period says so', async () => {
  api.getInvoice.mockResolvedValue({
    ...invoice,
    drivers: [],
    sale_count: 0,
    total_usd: '0.00',
    total_fee_usd: '0.0000',
  });
  renderPage();
  await build();
  expect(await screen.findByText('No completed sales in this period')).toBeInTheDocument();
  expect((await screen.findAllByText('$0.00')).length).toBeGreaterThan(0);
  expect(screen.getAllByText('$0.0000').length).toBeGreaterThan(0);
});

test('builds one invoice for all sponsors, stacked by sponsor', async () => {
  const beta = {
    ...invoice,
    sponsor: { id: 2, name: 'Beta Freight' },
    sale_count: 1,
    total_usd: '10.00',
    total_fee_usd: '0.1000',
    drivers: [
      {
        driver: { id: 30, name: 'Cara Driver', username: 'cara' },
        sale_count: 1,
        subtotal_usd: '10.00',
        fee_usd: '0.1000',
        items: [
          {
            reference: 'S-9',
            completed_at: '2026-11-12T10:00:00Z',
            product_name: 'Seat Cushion',
            unit_price_usd: '10.00',
            quantity: 1,
            line_total_usd: '10.00',
          },
        ],
      },
    ],
  };
  api.getInvoice.mockResolvedValue({
    sponsor: null,
    all_sponsors: true,
    start_date: null,
    end_date: null,
    generated_at: '2026-11-29T12:00:00Z',
    sale_count: invoice.sale_count + 1,
    total_usd: '92.45',
    fee_rate_percent: '1',
    total_fee_usd: '0.9245',
    invoices: [invoice, beta],
  });
  api.downloadInvoice.mockRejectedValue(new Error('offline'));
  renderPage();

  fireEvent.click(await screen.findByRole('button', { name: 'Sponsor organization' }));
  fireEvent.click(screen.getByRole('option', { name: 'All sponsors' }));
  fireEvent.click(screen.getByRole('button', { name: 'Build invoice' }));

  expect(await screen.findByRole('heading', { name: 'Invoice: All sponsors' })).toBeInTheDocument();
  expect(api.getInvoice).toHaveBeenCalledWith({ sponsorId: 'all', startDate: '', endDate: '' });
  expect(screen.getByText(/All dates · 4 sales · 2 sponsors/)).toBeInTheDocument();
  const alpha = screen.getByRole('region', { name: 'Alpha Logistics' });
  expect(within(alpha).getByRole('region', { name: /Alice Driver/ })).toBeInTheDocument();
  const betaSection = screen.getByRole('region', { name: 'Beta Freight' });
  expect(within(betaSection).getByText('Seat Cushion')).toBeInTheDocument();
  expect(within(betaSection).getByText('Beta Freight total')).toBeInTheDocument();
  const summary = screen.getByRole('group', { name: 'Invoice summary' });
  expect(within(summary).getByText('$92.45')).toBeInTheDocument();
  expect(screen.getByText('All sponsors total')).toBeInTheDocument();

  fireEvent.click(screen.getByRole('button', { name: 'Download CSV' }));
  await waitFor(() =>
    expect(api.downloadInvoice).toHaveBeenCalledWith(
      { sponsorId: 'all', startDate: '', endDate: '' },
      'csv',
    ),
  );
});
