// The sidebar menu: one entry per page, with the roles that see it (docs/security_checklist.md check 1).
// `key` = label in fr.nav, `icon` = name in components/Icon.jsx. The same `roles` list guards the route in App.jsx.
// Hiding an entry is a convenience only: the server refuses the data to the wrong role anyway.
const ALL = ["central_admin", "bank_admin", "bank_user"];
const ADMINS = ["central_admin", "bank_admin"];

export const MENU = [
  { key: "dashboard", path: "/", roles: ALL, icon: "dashboard" },
  { key: "forecasts", path: "/forecasts", roles: ALL, icon: "chart" },
  { key: "calendar", path: "/calendar", roles: ALL, icon: "calendar" },
  { key: "declare", path: "/declare", roles: ALL, icon: "plus" },
  { key: "validation", path: "/validation", roles: ADMINS, icon: "check" },
  { key: "alerts", path: "/alerts", roles: ALL, icon: "bell" },
  { key: "banks", path: "/banks", roles: ALL, icon: "bank" },
  { key: "model", path: "/model", roles: ALL, icon: "gauge" },
  { key: "audit", path: "/audit", roles: ADMINS, icon: "list" },
  { key: "admin", path: "/admin", roles: ["central_admin"], icon: "settings" },
];

// Full-screen pages outside the sidebar layout.
export const WALL = { key: "wall", path: "/wall", roles: ALL };

export const alertPath = (id) => `/alerts?${new URLSearchParams({ alert: id })}`;

export function calendarEventPath(eventId, alertId) {
  const params = new URLSearchParams({ event: eventId });
  if (alertId) params.set("alert", alertId);
  return `/calendar?${params}`;
}
