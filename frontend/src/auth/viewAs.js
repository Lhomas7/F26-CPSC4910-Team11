/**
 * The kind of account the person viewing as someone signed in with:
 * 'sponsor' for a sponsor user viewing as one of their drivers, otherwise
 * 'administrator'. Works on the viewed identity (from its impersonation
 * details) and on the returned account after the session ends.
 */
export function viewAsAccountLabel(user) {
  const role = user?.impersonation?.impersonator_role || user?.account_type;
  return role === 'sponsor' ? 'sponsor' : 'administrator';
}
