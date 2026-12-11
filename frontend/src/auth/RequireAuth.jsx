// Route guard: no user -> /login. With `roles`, other roles see an "access denied" message.
// This is only for a clean UI: the server refuses the data anyway (403/404).
import { Alert, Center, Loader } from "@mantine/core";
import { Navigate, useLocation } from "react-router-dom";
import { fr } from "../i18n/fr.js";
import { useAuth } from "./AuthContext.jsx";

export default function RequireAuth({ roles, children }) {
  const { user, ready } = useAuth();
  const location = useLocation();

  if (!ready) {
    return (
      <Center h="100vh">
        <Loader />
      </Center>
    );
  }
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (roles && !roles.includes(user.role)) {
    return (
      <Alert color="red" m="md">
        {fr.errors[403]}
      </Alert>
    );
  }
  return children;
}
