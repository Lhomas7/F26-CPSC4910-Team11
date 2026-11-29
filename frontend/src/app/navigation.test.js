import { navItemsFor } from './navigation';

const labels = (user) => navItemsFor(user).map((item) => item.label);

test('each account type gets its own sidebar', () => {
  expect(labels(null)).toEqual(['Home', 'FAQ', 'About']);
  expect(labels({ account_type: 'driver' })).toEqual([
    'Home',
    'Points',
    'Catalog',
    'Purchases',
    'My sponsors',
    'Sponsor info',
    'FAQ',
    'About',
  ]);
  expect(labels({ account_type: 'sponsor' })).toEqual([
    'Home',
    'Points',
    'Drivers',
    'Catalog',
    'Organization',
    'Bulk upload',
    'Reports',
    'FAQ',
    'About',
  ]);
  expect(labels({ account_type: 'admin' })).toEqual([
    'Home',
    'Users',
    'Bulk upload',
    'Reports',
    'FAQ',
    'About',
  ]);
});

test('viewing as a sponsor includes Catalog while administrator navigation does not', () => {
  expect(labels({ account_type: 'sponsor', impersonation: { active: true } })).toContain('Catalog');
  expect(labels({ account_type: 'admin' })).not.toContain('Catalog');
});

test('viewing as someone shows their sidebar', () => {
  const adminViewingAsDriver = { account_type: 'driver', impersonation: { active: true } };

  expect(labels(adminViewingAsDriver)).toEqual([
    'Home',
    'Points',
    'Catalog',
    'Purchases',
    'My sponsors',
    'Sponsor info',
    'FAQ',
    'About',
  ]);
});
