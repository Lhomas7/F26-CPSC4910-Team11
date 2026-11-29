import { readJson, request } from './client';

export async function getPurchases(page) {
  return readJson(await request(`/purchases/?page=${page}`));
}

export async function getPurchase(id) {
  return readJson(await request(`/purchases/${id}/`));
}

export async function getSponsorPurchases(driverId, page, { from, before }) {
  const params = new URLSearchParams({ page });
  if (from) params.set('completed_from', from);
  if (before) params.set('completed_before', before);
  return readJson(await request(`/sponsor/drivers/${driverId}/purchases/?${params}`));
}

export async function getSponsorPurchase(driverId, id) {
  return readJson(await request(`/sponsor/drivers/${driverId}/purchases/${id}/`));
}

/** Cancel the driver's own order while it is still placed; the points are refunded. */
export async function cancelPurchase(id) {
  return readJson(await request(`/purchases/${id}/cancel/`, { method: 'POST' }));
}

export async function cancelSponsorPurchase(driverId, id) {
  return readJson(
    await request(`/sponsor/drivers/${driverId}/purchases/${id}/cancel/`, { method: 'POST' }),
  );
}

/** Mark a driver's order 'shipped' or 'delivered'. */
export async function setSponsorPurchaseStatus(driverId, id, status) {
  return readJson(
    await request(`/sponsor/drivers/${driverId}/purchases/${id}/status/`, {
      method: 'POST',
      body: { status },
    }),
  );
}
