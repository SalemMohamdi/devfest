// Routes. Every page except /login sits inside <Layout> and needs a logged-in user.
// The wall screen (/wall) is full-screen, outside the sidebar layout.
// Pages are loaded on first visit (React.lazy): the login screen no longer downloads FullCalendar, Recharts, etc.
import { lazy, Suspense } from "react";
import { Center, Loader } from "@mantine/core";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import RequireAuth from "./auth/RequireAuth.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import Layout from "./components/Layout.jsx";
import Login from "./pages/Login.jsx";
import Placeholder from "./pages/Placeholder.jsx";
import { MENU, WALL } from "./routes.js";

const PAGES = {
  dashboard: lazy(() => import("./pages/Dashboard.jsx")),
  forecasts: lazy(() => import("./pages/Forecasts.jsx")),
  assistant: lazy(() => import("./pages/Assistant.jsx")),
  banks: lazy(() => import("./pages/Banks.jsx")),
  calendar: lazy(() => import("./pages/Calendar.jsx")),
  declare: lazy(() => import("./pages/DeclareEvent.jsx")),
  validation: lazy(() => import("./pages/Validation.jsx")),
  model: lazy(() => import("./pages/ModelQuality.jsx")),
  admin: lazy(() => import("./pages/Admin.jsx")),
  alerts: lazy(() => import("./pages/Alerts.jsx")),
  deviations: lazy(() => import("./pages/Deviations.jsx")),
  audit: lazy(() => import("./pages/Audit.jsx")),
};
const Wall = lazy(() => import("./pages/Wall.jsx"));

function PageLoading() {
  return (
    <Center mih={320}>
      <Loader />
    </Center>
  );
}

/** One page: lazy-loaded, with its own error screen so a rendering error never blanks the whole app. */
function Page({ children }) {
  const { pathname } = useLocation();
  return (
    <ErrorBoundary resetKey={pathname}>
      <Suspense fallback={<PageLoading />}>{children}</Suspense>
    </ErrorBoundary>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        path={WALL.path}
        element={
          <RequireAuth roles={WALL.roles}>
            <Page>
              <Wall />
            </Page>
          </RequireAuth>
        }
      />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        {MENU.map((item) => {
          const PageComponent = PAGES[item.key];
          return (
            <Route
              key={item.key}
              path={item.path}
              element={
                <RequireAuth roles={item.roles}>
                  <Page>{PageComponent ? <PageComponent /> : <Placeholder navKey={item.key} />}</Page>
                </RequireAuth>
              }
            />
          );
        })}
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
