// Who can see what. The sidebar is built from this list and the routes use
// the same role lists, so a link never shows up for a page that would refuse
// you. (The server still checks every request; hiding a link isn't security.)
// 'guest' means signed out.
export const NAV_ITEMS = [
  { to: '/', label: 'Home', icon: 'home', roles: ['guest', 'driver', 'sponsor', 'admin'] },
  { to: '/points', label: 'Points', icon: 'points', roles: ['driver', 'sponsor'] },
  { to: '/drivers', label: 'Drivers', icon: 'drivers', roles: ['sponsor'] },
  { to: '/catalog', label: 'Catalog', icon: 'catalog', roles: ['driver', 'sponsor'] },
  { to: '/purchases', label: 'Purchases', icon: 'purchases', roles: ['driver'] },
  { to: '/organization', label: 'Organization', icon: 'organization', roles: ['sponsor'] },
  { to: '/sponsors', label: 'My sponsors', icon: 'organization', roles: ['driver'] },
  { to: '/organization', label: 'Sponsor info', icon: 'about', roles: ['driver'] },
  { to: '/users', label: 'Users', icon: 'users', roles: ['admin'] },
  { to: '/bulk-upload', label: 'Bulk upload', icon: 'upload', roles: ['sponsor', 'admin'] },
  { to: '/reports', label: 'Reports', icon: 'reports', roles: ['sponsor', 'admin'] },
  { to: '/faq', label: 'FAQ', icon: 'help', roles: ['guest', 'driver', 'sponsor', 'admin'] },
  {
    to: '/about',
    label: 'About',
    icon: 'about',
    roles: ['guest', 'driver', 'sponsor', 'admin'],
  },
];

// Role lists for the signed-in-only pages, shared with AppRoutes.
export const PAGE_ROLES = {
  catalog: ['driver', 'sponsor'],
  catalogManage: ['sponsor'],
  points: ['driver', 'sponsor'],
  purchases: ['driver'],
  drivers: ['sponsor'],
  users: ['admin'],
  reports: ['admin'],
  // The Reports landing page and the audit log serve both roles.
  reportsHome: ['sponsor', 'admin'],
  auditReport: ['sponsor', 'admin'],
  organization: ['driver', 'sponsor'],
  sponsors: ['driver'],
  bulkUpload: ['sponsor', 'admin'],
};

/** The role the navigation should use for this user ('guest' when signed out). */
export function navRole(user) {
  return user?.account_type || 'guest';
}

/** Sidebar items for this user. While viewing as someone, it's their sidebar. */
export function navItemsFor(user) {
  const role = navRole(user);
  return NAV_ITEMS.filter((item) => item.roles.includes(role));
}
