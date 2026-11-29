import { useAuth } from 'auth/AuthContext';
import PointTrackingReportPage from './PointTrackingReportPage';
import SalesReportsPage from './SalesReportsPage';

/** /reports: administrators land on sales reports, sponsors on their own reports. */
export default function ReportsHomePage() {
  const { user } = useAuth();
  return user?.account_type === 'admin' ? <SalesReportsPage /> : <PointTrackingReportPage />;
}
