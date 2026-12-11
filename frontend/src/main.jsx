import React from "react";
import ReactDOM from "react-dom/client";
import { MantineProvider } from "@mantine/core";
import "@mantine/core/styles.css";
import "./styles.css";
import { BrowserRouter, useLocation } from "react-router-dom";
import App from "./App.jsx";
import { USE_MOCK } from "./api/client.js";
import { cssVariablesResolver, theme } from "./theme.js";
import { AuthProvider } from "./auth/AuthContext.jsx";
import { WALL } from "./routes.js";

if (USE_MOCK) console.info("[api] VITE_USE_MOCK=true: using src/api/mock/*.json, no backend calls");

/** Light everywhere; the wall screen (big office displays) is forced dark. Nothing is saved, so leaving it restores light. */
function ThemedApp() {
  const { pathname } = useLocation();
  return (
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver}
                     forceColorScheme={pathname === WALL.path ? "dark" : "light"}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MantineProvider>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <ThemedApp />
    </BrowserRouter>
  </React.StrictMode>,
);
