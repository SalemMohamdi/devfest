import React from "react";
import ReactDOM from "react-dom/client";
import { MantineProvider } from "@mantine/core";
import "@mantine/core/styles.css";
import "./styles.css";
import { BrowserRouter } from "react-router-dom";
import App from "./App.jsx";
import { USE_MOCK } from "./api/client.js";
import { theme } from "./theme.js";
import { AuthProvider } from "./auth/AuthContext.jsx";

if (USE_MOCK) console.info("[api] VITE_USE_MOCK=true: using src/api/mock/*.json, no backend calls");

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <MantineProvider theme={theme} defaultColorScheme="light">
      <BrowserRouter>
        <AuthProvider>
          <App />
        </AuthProvider>
      </BrowserRouter>
    </MantineProvider>
  </React.StrictMode>,
);
