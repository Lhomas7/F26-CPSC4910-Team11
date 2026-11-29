import { Navigate, Route, Routes, useLocation } from 'react-router-dom';

import { useAuth } from 'auth/AuthContext';
import StatePanel from 'components/feedback/StatePanel';
import { AboutPage } from 'features/about';
import { FaqPage } from 'features/help';
import { AccountPage } from 'features/accounts';
import {
  AddUserPage,
  AdminAccountPage,
  AdminUsersPage,
  DriverAccountPage,
  SponsorAccountPage,
} from 'features/admin-users';
import { ForgotPasswordPage, LoginPage, ResetPasswordPage } from 'features/authentication';
import { DriverDetailPage, DriverListPage } from 'features/drivers';
import { AddProductPage, CatalogPage, ImportProductPage } from 'features/catalog';
import { BulkUploadPage } from 'features/bulk-upload';
import { WelcomePage } from 'features/home';
import { PrivacyPage, TermsPage } from 'features/legal';
import { OrganizationPage } from 'features/organization';
import { PlaygroundPage } from 'features/playground';
import { PointsPage } from 'features/points';
import { MySponsorsPage } from 'features/sponsors';
import {
  DriverPurchaseDetailPage,
  DriverPurchaseHistoryPage,
  SponsorPurchaseDetailPage,
  SponsorPurchaseHistoryPage,
} from 'features/purchases';
import { AuditReportPage, InvoicePage, ReportsHomePage } from 'features/reports';
import { AppLayout } from './AppLayout';
import { PAGE_ROLES } from './navigation';

// Signed-in pages. `roles` limits a page to some account types; everyone else
// gets a 403 panel instead of a page that would only fail to load.
function RequireAuth({ roles, children }) {
  const { loading, user } = useAuth();
  const location = useLocation();

  if (loading) return <p>Loading…</p>;
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />;
  if (roles && !roles.includes(user.account_type)) {
    return (
      <main className="forbidden-page">
        <StatePanel headingLevel={1} title="You don't have access to this page">
          <p>This page isn&apos;t available for your account type.</p>
        </StatePanel>
      </main>
    );
  }
  return children;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password/:uid/:token" element={<ResetPasswordPage />} />
      <Route path="/terms" element={<TermsPage />} />
      <Route path="/privacy" element={<PrivacyPage />} />
      {/* Unlinked sandbox for the drawn assets in components/assets. */}
      <Route path="/playground" element={<PlaygroundPage />} />
      <Route element={<AppLayout />}>
        <Route path="/" element={<WelcomePage />} />
        <Route
          path="/catalog"
          element={
            <RequireAuth roles={PAGE_ROLES.catalog}>
              <CatalogPage />
            </RequireAuth>
          }
        />
        <Route
          path="/catalog/new"
          element={
            <RequireAuth roles={PAGE_ROLES.catalogManage}>
              <AddProductPage />
            </RequireAuth>
          }
        />
        <Route
          path="/catalog/import"
          element={
            <RequireAuth roles={PAGE_ROLES.catalogManage}>
              <ImportProductPage />
            </RequireAuth>
          }
        />
        <Route
          path="/points"
          element={
            <RequireAuth roles={PAGE_ROLES.points}>
              <PointsPage />
            </RequireAuth>
          }
        />
        <Route
          path="/purchases"
          element={
            <RequireAuth roles={PAGE_ROLES.purchases}>
              <DriverPurchaseHistoryPage />
            </RequireAuth>
          }
        />
        <Route
          path="/purchases/:purchaseId"
          element={
            <RequireAuth roles={PAGE_ROLES.purchases}>
              <DriverPurchaseDetailPage />
            </RequireAuth>
          }
        />
        <Route
          path="/drivers"
          element={
            <RequireAuth roles={PAGE_ROLES.drivers}>
              <DriverListPage />
            </RequireAuth>
          }
        />
        <Route
          path="/account"
          element={
            <RequireAuth>
              <AccountPage />
            </RequireAuth>
          }
        />
        <Route
          path="/users"
          element={
            <RequireAuth roles={PAGE_ROLES.users}>
              <AdminUsersPage />
            </RequireAuth>
          }
        />
        <Route
          path="/reports"
          element={
            <RequireAuth roles={PAGE_ROLES.reportsHome}>
              <ReportsHomePage />
            </RequireAuth>
          }
        />
        <Route
          path="/reports/audit"
          element={
            <RequireAuth roles={PAGE_ROLES.auditReport}>
              <AuditReportPage />
            </RequireAuth>
          }
        />
        <Route
          path="/reports/invoices"
          element={
            <RequireAuth roles={PAGE_ROLES.reports}>
              <InvoicePage />
            </RequireAuth>
          }
        />
        <Route
          path="/users/new"
          element={
            <RequireAuth roles={PAGE_ROLES.users}>
              <AddUserPage />
            </RequireAuth>
          }
        />
        <Route
          path="/users/sponsors/:userId"
          element={
            <RequireAuth roles={PAGE_ROLES.users}>
              <SponsorAccountPage />
            </RequireAuth>
          }
        />
        <Route
          path="/users/drivers/:userId"
          element={
            <RequireAuth roles={PAGE_ROLES.users}>
              <DriverAccountPage />
            </RequireAuth>
          }
        />
        <Route
          path="/users/admins/:userId"
          element={
            <RequireAuth roles={PAGE_ROLES.users}>
              <AdminAccountPage />
            </RequireAuth>
          }
        />
        <Route
          path="/drivers/:driverId"
          element={
            <RequireAuth roles={PAGE_ROLES.drivers}>
              <DriverDetailPage />
            </RequireAuth>
          }
        />
        <Route
          path="/sponsors"
          element={
            <RequireAuth roles={PAGE_ROLES.sponsors}>
              <MySponsorsPage />
            </RequireAuth>
          }
        />
        <Route
          path="/organization"
          element={
            <RequireAuth roles={PAGE_ROLES.organization}>
              <OrganizationPage />
            </RequireAuth>
          }
        />
        <Route
          path="/bulk-upload"
          element={
            <RequireAuth roles={PAGE_ROLES.bulkUpload}>
              <BulkUploadPage />
            </RequireAuth>
          }
        />
        <Route path="/about" element={<AboutPage />} />
        <Route path="/faq" element={<FaqPage />} />
        <Route
          path="/drivers/:driverId/purchases"
          element={
            <RequireAuth roles={PAGE_ROLES.drivers}>
              <SponsorPurchaseHistoryPage />
            </RequireAuth>
          }
        />
        <Route
          path="/drivers/:driverId/purchases/:purchaseId"
          element={
            <RequireAuth roles={PAGE_ROLES.drivers}>
              <SponsorPurchaseDetailPage />
            </RequireAuth>
          }
        />
      </Route>
    </Routes>
  );
}
