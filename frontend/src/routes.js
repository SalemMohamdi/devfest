// The sidebar menu: one entry per page, with the roles that see it (docs/security_checklist.md check 1).
// `key` = label in fr.nav, `icon` = name in components/Icon.jsx, `group` = sidebar section (fr.navGroups, order of NAV_GROUPS). The same `roles` list guards the route in App.jsx.
// Hiding an entry is a convenience only: the server refuses the data to the wrong role anyway.
const ALL = ["central_admin", "bank_admin", "bank_user"];
const ADMINS = ["central_admin", "bank_admin"];

export const ASSISTANT_PATH = "/assistant";

export const MENU = [
  { key: "dashboard", path: "/", roles: ALL, icon: "dashboard", group: "pilotage" },
  { key: "forecasts", path: "/forecasts", roles: ALL, icon: "chart", group: "pilotage" },
  // nav: false = no sidebar entry. The assistant opens from its floating button (components/AssistantWidget.jsx).
  { key: "assistant", path: ASSISTANT_PATH, roles: ALL, icon: "sparkles", group: "pilotage", nav: false },
  { key: "calendar", path: "/calendar", roles: ALL, icon: "calendar", group: "events" },
  { key: "declare", path: "/declare", roles: ALL, icon: "plus", group: "events" },
  { key: "validation", path: "/validation", roles: ADMINS, icon: "check", group: "events" },
  { key: "alerts", path: "/alerts", roles: ALL, icon: "bell", group: "pilotage" },
  { key: "deviations", path: "/deviations", roles: ALL, icon: "search", group: "pilotage" },
  { key: "banks", path: "/banks", roles: ALL, icon: "bank", group: "pilotage" },
  { key: "model", path: "/model", roles: ALL, icon: "gauge", group: "supervision" },
  { key: "audit", path: "/audit", roles: ADMINS, icon: "list", group: "supervision" },
  { key: "admin", path: "/admin", roles: ["central_admin"], icon: "settings", group: "admin" },
];

// Sidebar sections, in display order.
export const NAV_GROUPS = ["pilotage", "events", "supervision", "admin"];

// Full-screen pages outside the sidebar layout.
export const WALL = { key: "wall", path: "/wall", roles: ALL };

export const alertPath = (id) => `/alerts?${new URLSearchParams({ alert: id })}`;

export function calendarEventPath(eventId, alertId) {
  const params = new URLSearchParams({ event: eventId });
  if (alertId) params.set("alert", alertId);
  return `/calendar?${params}`;
}
