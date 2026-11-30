import { readJson, request } from './client';

export function getAdminUsers({ search = '', role = '' } = {}) {
  const params = new URLSearchParams();
  if (search) params.set('search', search);
  if (role && role !== 'all') params.set('role', role);
  const query = params.toString();
  return request(`/admin/users/${query ? `?${query}` : ''}`).then(readJson);
}

export function getAdminSponsorOrganizations() {
  return request('/admin/sponsor-organizations/').then(readJson);
}

export function createAdminUser(data) {
  return request('/admin/users/', { method: 'POST', body: data }).then(readJson);
}

export function getAdminAccount(userId) {
  return request(`/admin/admins/${userId}/`).then(readJson);
}

export function updateAdminAccount(userId, data) {
  return request(`/admin/admins/${userId}/`, { method: 'PATCH', body: data }).then(readJson);
}

/** Set a new password for another account; the admin confirms with their own password. */
export function setUserPassword(userId, { password, password_confirm, current_password }) {
  return request(`/admin/users/${userId}/set-password/`, {
    method: 'POST',
    body: { password, password_confirm, current_password },
  }).then(readJson);
}

/** Permanently delete an account; the admin confirms with their own password. */
function deleteAccount(path, currentPassword) {
  return request(path, { method: 'DELETE', body: { current_password: currentPassword } }).then(
    readJson,
  );
}

export function deleteAdminAccount(userId, currentPassword) {
  return deleteAccount(`/admin/admins/${userId}/`, currentPassword);
}

export function deleteAdminSponsor(userId, currentPassword) {
  return deleteAccount(`/admin/sponsors/${userId}/`, currentPassword);
}

export function deleteAdminDriver(userId, currentPassword) {
  return deleteAccount(`/admin/drivers/${userId}/`, currentPassword);
}

export function getAdminSponsor(userId) {
  return request(`/admin/sponsors/${userId}/`).then(readJson);
}

export function updateAdminSponsor(userId, data) {
  return request(`/admin/sponsors/${userId}/`, { method: 'PATCH', body: data }).then(readJson);
}

export function getAdminDriver(userId) {
  return request(`/admin/drivers/${userId}/`).then(readJson);
}

export function updateAdminDriver(userId, data) {
  return request(`/admin/drivers/${userId}/`, { method: 'PATCH', body: data }).then(readJson);
}

/** Add a driver to sponsors, approved immediately. Returns the updated driver. */
export function assignDriverSponsors(userId, sponsorIds) {
  return request(`/admin/drivers/${userId}/sponsors/`, {
    method: 'POST',
    body: { sponsor_ids: sponsorIds },
  }).then(readJson);
}

/** Remove one of a driver's sponsors, with a required reason. Returns the updated driver. */
export function removeDriverSponsor(userId, sponsorId, reason) {
  return request(`/admin/drivers/${userId}/sponsors/${sponsorId}/remove/`, {
    method: 'POST',
    body: { reason },
  }).then(readJson);
}

export function startAdminImpersonation(userId) {
  return request(`/admin/impersonation/${userId}/`, { method: 'POST' }).then(readJson);
}

export function stopAdminImpersonation() {
  return request('/admin/impersonation/stop/', { method: 'POST' }).then(readJson);
}

export function getRegistrationSettings() {
  return request('/admin/registration-settings/').then(readJson);
}

export function updateRegistrationSettings(data) {
  return request('/admin/registration-settings/', { method: 'PATCH', body: data }).then(readJson);
}

/** Every organization with its settings and sponsor and driver counts, for managing them. */
export function getAdminOrganizationDetails() {
  return request('/admin/sponsor-organizations/?detail=1').then(readJson);
}

export function createAdminOrganization(data) {
  return request('/admin/sponsor-organizations/', { method: 'POST', body: data }).then(readJson);
}

/** Change an organization's details or settings, or deactivate it with `{ is_active: false }`. */
export function updateAdminOrganization(companyId, data) {
  return request(`/admin/sponsor-organizations/${companyId}/`, {
    method: 'PATCH',
    body: data,
  }).then(readJson);
}
