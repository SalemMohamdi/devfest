// The sidebar menu: one entry per page, with the roles that see it (docs/security_checklist.md check 1).
// `key` = label in fr.nav. The same `roles` list guards the route in App.jsx.
const ALL = ["central_admin", "bank_admin", "bank_user"];
const ADMINS = ["central_admin", "bank_admin"];

export const MENU = [
  { key: "dashboard", path: "/", roles: ALL },
  { key: "calendar", path: "/calendar", roles: ALL },
  { key: "declare", path: "/declare", roles: ALL },
  { key: "validation", path: "/validation", roles: ADMINS },
  { key: "alerts", path: "/alerts", roles: ALL },
  { key: "model", path: "/model", roles: ALL },
  { key: "audit", path: "/audit", roles: ADMINS },
  { key: "admin", path: "/admin", roles: ["central_admin"] },
];
