import { useAuth } from 'auth/AuthContext';

/**
 * True while a sponsor user is viewing as this driver. The server keeps the
 * driver on that sponsor's catalog and points, so switching sponsors and
 * applying to others are unavailable.
 */
export default function useSponsorPinned() {
  const { user } = useAuth();
  return Boolean(user?.impersonation?.active && user.impersonation.impersonator_role === 'sponsor');
}
