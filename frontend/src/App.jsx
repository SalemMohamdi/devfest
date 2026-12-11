// Routes. Every page except /login sits inside <Layout> and needs a logged-in user.
// Pages not built yet show <Placeholder>; replace them as FE-3..FE-8 / DO-7 land.
import { Navigate, Route, Routes } from "react-router-dom";
import RequireAuth from "./auth/RequireAuth.jsx";
import Layout from "./components/Layout.jsx";
import AlertsPage from "./pages/Alerts.jsx";
import AuditPage from "./pages/Audit.jsx";
import CalendarPage from "./pages/Calendar.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import DeclareEvent from "./pages/DeclareEvent.jsx";
import Login from "./pages/Login.jsx";
import Placeholder from "./pages/Placeholder.jsx";
import Validation from "./pages/Validation.jsx";
import ModelQuality from "./pages/ModelQuality.jsx";
import Admin from "./pages/Admin.jsx";
import { MENU } from "./routes.js";

const PAGES = {
  dashboard: <Dashboard />,
  calendar: <CalendarPage />,
  declare: <DeclareEvent />,
  validation: <Validation />,
  model: <ModelQuality />,
  admin: <Admin />,
  alerts: <AlertsPage />,
  audit: <AuditPage />,
};

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        {MENU.map((item) => (
          <Route
            key={item.key}
            path={item.path}
            element={<RequireAuth roles={item.roles}>{PAGES[item.key] ?? <Placeholder navKey={item.key} />}</RequireAuth>}
          />
        ))}
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
