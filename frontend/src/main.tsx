import { StrictMode, useEffect, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { Provider } from "react-redux";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { MsalProvider } from "@azure/msal-react";
import { store, useAppDispatch, useAppSelector } from "./app/store";
import { ColorModeProvider } from "./app/colorMode";
import { msalInstance } from "./auth/msal";
import { isStaff, refreshSession, setSession } from "./api/api";
import Layout from "./components/Layout";
import { Loading } from "./components/common";
import { ForgotPasswordPage, LoginPage, RegisterPage, ResetPasswordPage } from "./features/auth/AuthPages";
import { ProductsPage } from "./features/customer/Products";
import {
  CheckoutPage, ClaimDetailPage, ClaimsPage, DocumentsPage, NewClaimPage, OverviewPage, PaymentsPage, PoliciesPage, PolicyDetailPage,
  ProfilePage, QuotesPage, SearchPage,
} from "./features/customer/Pages";
import AssistantPage from "./features/customer/Assistant";
import ComparePage from "./features/customer/Compare";
import LandingPage from "./features/customer/Landing";
import NotificationsPage from "./features/customer/Notifications";
import { PoliciesAdminPage, RiskRulesPage } from "./features/admin/AdminPlus";
import {
  AdminDashboard, AnalyticsPage, ApprovalsPage, AuditPage, ClaimsDeskPage, DocumentsAdminPage, NotificationsAdminPage, RulesetsPage, UsersPage,
} from "./features/admin/Admin";

/** Restores the session after a reload using the HttpOnly refresh cookie (tokens are never stored in localStorage). */
function SessionGate({ children }: { children: ReactNode }) {
  const dispatch = useAppDispatch();
  const [ready, setReady] = useState(false);
  useEffect(() => {
    refreshSession()
      .then((d) => { if (d?.access_token) dispatch(setSession({ token: d.access_token, user: d.user })); })
      .finally(() => setReady(true));
  }, [dispatch]);
  return ready ? <>{children}</> : <Loading label="Starting" />;
}

function RequireAuth({ staff, children }: { staff?: boolean; children: ReactNode }) {
  const { token, user } = useAppSelector((s) => s.auth);
  if (!token) return <Navigate to="/login" replace />;
  if (staff && !isStaff(user)) return <Navigate to="/app" replace />;
  return <>{children}</>;
}

function Home() {
  const user = useAppSelector((s) => s.auth.user);
  if (!user) return <LandingPage />;
  return <Navigate to={isStaff(user) && !user.roles.includes("CUSTOMER") ? "/admin" : "/app"} replace />;
}

function Providers({ children }: { children: ReactNode }) {
  const inner = <Provider store={store}><ColorModeProvider>{children}</ColorModeProvider></Provider>;
  return msalInstance ? <MsalProvider instance={msalInstance}>{inner}</MsalProvider> : inner;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Providers>
        <BrowserRouter>
          <SessionGate>
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/forgot-password" element={<ForgotPasswordPage />} />
              <Route path="/reset-password" element={<ResetPasswordPage />} />
              <Route path="/app" element={<RequireAuth><Layout area="customer" /></RequireAuth>}>
                <Route index element={<OverviewPage />} />
                <Route path="products" element={<ProductsPage />} />
                <Route path="quotes" element={<QuotesPage />} />
                <Route path="compare" element={<ComparePage />} />
                <Route path="notifications" element={<NotificationsPage />} />
                <Route path="policies" element={<PoliciesPage />} />
                <Route path="policies/:id" element={<PolicyDetailPage />} />
                <Route path="payments" element={<PaymentsPage />} />
                <Route path="checkout/:id" element={<CheckoutPage />} />
                <Route path="claims" element={<ClaimsPage />} />
                <Route path="claims/new" element={<NewClaimPage />} />
                <Route path="claims/:id" element={<ClaimDetailPage />} />
                <Route path="documents" element={<DocumentsPage />} />
                <Route path="assistant" element={<AssistantPage />} />
                <Route path="search" element={<SearchPage />} />
                <Route path="profile" element={<ProfilePage />} />
              </Route>
              <Route path="/admin" element={<RequireAuth staff><Layout area="admin" /></RequireAuth>}>
                <Route index element={<AdminDashboard />} />
                <Route path="approvals" element={<ApprovalsPage />} />
                <Route path="claims" element={<ClaimsDeskPage />} />
                <Route path="rulesets" element={<RulesetsPage />} />
                <Route path="risk-rules" element={<RiskRulesPage />} />
                <Route path="policies" element={<PoliciesAdminPage />} />
                <Route path="users" element={<UsersPage />} />
                <Route path="documents" element={<DocumentsAdminPage />} />
                <Route path="notifications" element={<NotificationsAdminPage />} />
                <Route path="analytics" element={<AnalyticsPage />} />
                <Route path="audit" element={<AuditPage />} />
                <Route path="assistant" element={<AssistantPage />} />
              </Route>
              <Route path="*" element={<Home />} />
            </Routes>
          </SessionGate>
        </BrowserRouter>
    </Providers>
  </StrictMode>,
);
