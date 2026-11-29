import { useAuth } from 'auth/AuthContext';
import AuditReportPage from './AuditReportPage';
import SalesReportsPage from './SalesReportsPage';

/** /reports: administrators land on sales reports, sponsors on their own reports. */
export default function ReportsHomePage() {
  const { user } = useAuth();
  return user?.account_type === 'admin' ? <SalesReportsPage /> : <AuditReportPage />;
}
