import { downloadInvoice, getInvoice, getSalesReport } from './reports';

beforeEach(() => {
  global.fetch = jest.fn().mockResolvedValue({
    ok: true,
    status: 200,
    headers: new Headers(),
    json: async () => ({}),
    blob: async () => new Blob(['invoice']),
  });
});

afterEach(() => jest.restoreAllMocks());

test.each(['all', '12'])(
  'preserves invoice sponsor scope %s for viewing and exporting',
  async (sponsorId) => {
    await getInvoice({ sponsorId, startDate: '2026-11-01' });
    await downloadInvoice({ sponsorId, startDate: '2026-11-01' }, 'csv');
    const queries = global.fetch.mock.calls.map(
      ([url]) => new URL(url, 'http://localhost').searchParams,
    );
    for (const query of queries) {
      expect(query.get('sponsor_id')).toBe(sponsorId);
      expect(query.get('start_date')).toBe('2026-11-01');
    }
    expect(queries[1].get('file_format')).toBe('csv');
  },
);

test('sales reports still omit their default all-sponsor filter', async () => {
  await getSalesReport({ sponsorId: 'all', groupBy: 'sponsor' });
  expect(
    new URL(global.fetch.mock.calls[0][0], 'http://localhost').searchParams.has('sponsor_id'),
  ).toBe(false);
});
