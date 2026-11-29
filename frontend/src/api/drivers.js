import { readJson, request } from './client';

export function getDrivers() {
  return request('/sponsor/drivers/').then(readJson);
}

export function getDriver(driverId) {
  return request(`/sponsor/drivers/${driverId}/`).then(readJson);
}

export function approveDriver(driverId) {
  return request(`/sponsor/drivers/${driverId}/approve/`, { method: 'POST' }).then(readJson);
}

export function linkDriver(username) {
  return request('/sponsor/drivers/link/', { method: 'POST', body: { username } }).then(readJson);
}

/** The signed-in driver's sponsors, each with its own balance, and the active one. */
export function getMySponsors() {
  return request('/driver/sponsors/').then(readJson);
}

export function applyToSponsors(sponsorIds) {
  return request('/driver/sponsors/apply/', {
    method: 'POST',
    body: { sponsor_ids: sponsorIds },
  }).then(readJson);
}

/** Choose which sponsor's catalog, cart, and points the driver is using. */
export function setActiveSponsor(sponsorId) {
  return request('/driver/sponsors/active/', {
    method: 'POST',
    body: { sponsor_id: sponsorId },
  }).then(readJson);
}

export function adjustDriverPoints(driverId, pointChange, reason) {
  return request(`/sponsor/drivers/${driverId}/points/`, {
    method: 'POST',
    body: { point_change: pointChange, reason },
  }).then(readJson);
}

/** Point history, newest first: a driver's own, or a sponsor's organization's (optionally one driver). */
export function getPointHistory({ driver, limit } = {}) {
  const params = new URLSearchParams();
  if (driver) params.set('driver', driver);
  if (limit) params.set('limit', limit);
  const query = params.toString();
  return request(`/points/${query ? `?${query}` : ''}`).then(readJson);
}

/** A driver's balance with your organization after each change, oldest first. */
export function getPointTimeline(driverId) {
  return request(`/sponsor/drivers/${driverId}/points-timeline/`).then(readJson);
}

/** Undo one of your organization's point adjustments; it leaves history and the balance. */
export function undoPointChange(transactionId) {
  return request(`/points/${transactionId}/undo/`, { method: 'POST' }).then(readJson);
}

/** Reject a pending driver or drop an approved one; the server records the reason. */
export function removeDriver(driverId, reason) {
  return request(`/sponsor/drivers/${driverId}/remove/`, { method: 'POST', body: { reason } }).then(
    readJson,
  );
}

/** The signed-in sponsor's point alert choices for one driver. */
export function getDriverAlerts(driverId) {
  return request(`/sponsor/drivers/${driverId}/alerts/`).then(readJson);
}

export function updateDriverAlerts(driverId, data) {
  return request(`/sponsor/drivers/${driverId}/alerts/`, { method: 'PATCH', body: data }).then(
    readJson,
  );
}

/** A read-only copy of which alerts the driver has turned on. */
export function getDriverAlertSettings(driverId) {
  return request(`/sponsor/drivers/${driverId}/notification-preferences/`).then(readJson);
}

/** Example behaviors that earn or cost points: a driver's sponsor's, or a sponsor's own. */
export function getBehaviors() {
  return request('/points/behaviors/').then(readJson);
}

export function createBehavior(data) {
  return request('/points/behaviors/', { method: 'POST', body: data }).then(readJson);
}

export function updateBehavior(behaviorId, data) {
  return request(`/points/behaviors/${behaviorId}/`, { method: 'PATCH', body: data }).then(
    readJson,
  );
}

export function deleteBehavior(behaviorId) {
  return request(`/points/behaviors/${behaviorId}/`, { method: 'DELETE' }).then(readJson);
}

/** Change a driver's name or phone, or your organization's own details about them. */
export function updateDriverProfile(driverId, data) {
  return request(`/sponsor/drivers/${driverId}/profile/`, { method: 'PATCH', body: data }).then(
    readJson,
  );
}

/** Internal notes your organization keeps about a driver, newest first. */
export function getDriverNotes(driverId) {
  return request(`/sponsor/drivers/${driverId}/notes/`).then(readJson);
}

export function addDriverNote(driverId, body) {
  return request(`/sponsor/drivers/${driverId}/notes/`, { method: 'POST', body: { body } }).then(
    readJson,
  );
}

/** Only the sponsor who wrote a note can delete it. */
export function deleteDriverNote(driverId, noteId) {
  return request(`/sponsor/drivers/${driverId}/notes/${noteId}/`, { method: 'DELETE' }).then(
    readJson,
  );
}

/** Start viewing as one of the sponsor's approved drivers. */
export function startSponsorViewAs(driverId) {
  return request(`/sponsor/drivers/${driverId}/view-as/`, { method: 'POST' }).then(readJson);
}

export function getPointRules() {
  return request('/sponsor/point-rules/').then(readJson);
}

export function createPointRule(data) {
  return request('/sponsor/point-rules/', { method: 'POST', body: data }).then(readJson);
}

export function updatePointRule(ruleId, data) {
  return request(`/sponsor/point-rules/${ruleId}/`, { method: 'PATCH', body: data }).then(readJson);
}

export function deletePointRule(ruleId) {
  return request(`/sponsor/point-rules/${ruleId}/`, { method: 'DELETE' }).then(readJson);
}

/** Award or deduct points for several drivers at once; `driverIds` may be 'all'. */
export function adjustDriversPoints(driverIds, pointChange, reason) {
  return request('/sponsor/drivers/bulk-points/', {
    method: 'POST',
    body: { driver_ids: driverIds, point_change: pointChange, reason },
  }).then(readJson);
}
