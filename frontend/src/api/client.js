// api/client.js — the ONLY place the frontend talks to the backend (CLAUDE.md §10). Owner: M3.
//
// VITE_USE_MOCK=true  -> every function returns the JSON files in ./mock/ (no backend needed).
// VITE_USE_MOCK=false -> real calls to /api (Vite proxies them to http://localhost:8000).
//
// Every function returns a Promise of the response JSON. On error it throws an ApiError
// { status, detail, message } where message is already in French (fr.errors). A 401 also logs the user out.
// Paths and JSON keys follow ARCHITECTURE.md §7 exactly. Change them only with a contract PR.

import { fr } from "../i18n/fr.js";
import { parseIso, toIso } from "../utils/time.js";

export const USE_MOCK = import.meta.env.VITE_USE_MOCK === "true";

const TOKEN_KEY = "tf_token";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

/** Fired on 401 so the AuthContext (FE-2) can send the user back to the login page. */
export const LOGOUT_EVENT = "tf:logout";

export class ApiError extends Error {
  constructor(status, detail) {
    super(fr.errors[status] ?? (typeof detail === "string" ? detail : fr.errors.network));
    this.status = status;
    this.detail = detail;
  }
}

// ------------------------------------------------------------------ real HTTP
function query(params) {
  const clean = Object.entries(params ?? {}).filter(([, v]) => v !== undefined && v !== null && v !== "");
  return clean.length ? "?" + new URLSearchParams(clean).toString() : "";
}

async function http(method, path, { params, body } = {}) {
  const headers = { Accept: "application/json" };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  let res;
  try {
    res = await fetch(`/api${path}${query(params)}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, fr.errors.network);
  }

  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && path !== "/auth/login") {
      setToken(null);
      window.dispatchEvent(new Event(LOGOUT_EVENT));
    }
    throw new ApiError(res.status, data?.detail);
  }
  return data;
}

// ------------------------------------------------------------------ mock mode
// ./mock/*.json are separate chunks, downloaded only the first time mock mode needs them.
// With VITE_USE_MOCK=false they are never fetched, so the 268 KB of fake data stay out of the real app.
// After loading: MOCKS = { "auth_login": {...}, "events": [...], ... }
const MOCK_FILES = import.meta.glob("./mock/*.json", { import: "default" });
let MOCKS = {};
let mocksLoading = null;

function loadMocks() {
  mocksLoading ??= Promise.all(
    Object.entries(MOCK_FILES).map(async ([file, load]) => [file.replace("./mock/", "").replace(".json", ""), await load()]),
  ).then((entries) => {
    MOCKS = Object.fromEntries(entries);
  });
  return mocksLoading;
}

const clone = (x) => (x == null ? x : structuredClone(x));
const delay = (ms = 150) => new Promise((r) => setTimeout(r, ms));

async function mock(name, transform) {
  await Promise.all([delay(), loadMocks()]);
  const data = clone(MOCKS[name]);
  if (data === undefined) throw new ApiError(404, `mock ${name}.json missing`);
  return transform ? transform(data) : data;
}

function mockUser() {
  const id = (getToken() ?? "").replace("mock-token-", "");
  return MOCKS.auth_demo_accounts.find((u) => u.user_id === id) ?? null;
}

function canMockValidate(user, event) {
  return user?.role === "central_admin" || (
    user?.role === "bank_admin" && user.bank_id === event.bank_id && event.visibility === "organisation_uniquement"
  );
}

export function calendarWhatIfActions(event, user) {
  if (event.source === "declared") {
    const sameScope = user.role === "central_admin" || user.bank_id === event.bank_id;
    return sameScope && event.status === "approuve" ? ["remove", "move"] : [];
  }
  if (event.status === "propose") return ["confirm"];
  if (event.status === "estime") return ["remove", "move", "impact", "confirm"];
  return event.status === "confirme" ? ["remove", "move", "impact"] : [];
}

function mockCalendarWhatIf(events, id, { action, bank_id, start, impact }) {
  const user = mockUser();
  if (!user) throw new ApiError(401);
  const event = events.find((e) => e.event_id === id);
  if (!event) throw new ApiError(404);
  const central = user.role === "central_admin";
  if (event.bank_id && event.bank_id !== user.bank_id && !central) {
    const visible = event.status === "approuve" && event.visibility !== "organisation_uniquement";
    throw new ApiError(visible ? 403 : 404);
  }
  if (!calendarWhatIfActions(event, user).includes(action)) throw new ApiError(409);
  const bank = bank_id ?? event.bank_id ?? user.bank_id ?? MOCKS.banks[0].bank_id;
  if (event.bank_id && bank !== event.bank_id) throw new ApiError(422);
  if (!central && bank !== user.bank_id) throw new ApiError(403);

  const variant = action === "remove" ? null : { ...event };
  if (action === "move") {
    variant.start = start;
    variant.end = toIso(parseIso(start) + parseIso(event.end) - parseIso(event.start));
  } else if (action === "impact") {
    variant.impact = impact;
  }
  const fixture = MOCKS.forecasts_scenario;
  const hasFixture = id === "CAL_0010" && bank === fixture.bank_id;
  // The offline holiday example uses fixed mock reductions on the existing bank-total series.
  const reductions = { faible: 0.04, moyen: 0.08, eleve: 0.12 };
  const estimate = (p, e) => (
    e && e.start.slice(0, 13) <= p.ts.slice(0, 13) && p.ts.slice(0, 13) <= e.end.slice(0, 13)
      ? Math.round(p.yhat * (1 - reductions[e.impact])) : p.yhat
  );
  return {
    as_of: fixture.as_of, bank_id: bank, channels: hasFixture ? event.channels : [], fallback: false,
    scenario_period: variant ? [variant.start, variant.end] : null,
    points: hasFixture ? fixture.points.map((p) => ({
      ts: p.ts, lead: p.lead, yhat: estimate(p, event), scenario_yhat: estimate(p, variant),
    })) : [],
  };
}

// ------------------------------------------------------------------ the API (ARCHITECTURE.md §7)
export const api = USE_MOCK
  ? {
      // auth — any demo account logs in with any password in mock mode
      login: (user_id) =>
        mock("auth_demo_accounts", (accounts) => {
          const user = accounts.find((u) => u.user_id === user_id);
          if (!user) throw new ApiError(401, "Invalid user_id or password");
          return { access_token: `mock-token-${user_id}`, user };
        }),
      me: () =>
        mock("auth_me", () => {
          const user = mockUser();
          if (!user) throw new ApiError(401, "Not authenticated");
          return user;
        }),
      getDemoAccounts: () => mock("auth_demo_accounts"),

      // reference data
      getMeta: () => mock("meta"),
      getBanks: () => mock("banks"),
      getAssistantStatus: () => Promise.resolve({ status: "live_only" }),

      // history + forecasts
      getHistory: () => mock("history"),
      getForecast: (params = {}) =>
        mock(params.bank_id === "BNK_02" ? "forecasts_bnk02" : params.scenario ? "forecasts_scenario" : "forecasts"),
      getForecastSummary: () => mock("forecasts_summary"),
      getWindowAdvice: () => mock("forecast_windows"),
      getDeviations: () => mock("deviations"),
      dismissDeviation: (id, comment) =>
        mock("deviations", (d) => ({ ...d.items.find((i) => i.deviation_id === id), status: "ignore",
          review: { actor_user_id: mockUser()?.user_id, reviewed_at: d.window_end, comment } })),
      runForecast: () => mock("forecast_run"),

      // events
      getEvents: () => mock("events"),
      getEvent: (id) => mock("events", (all) => all.find((e) => e.event_id === id) ?? clone(MOCKS.event_detail)),
      createEvent: (body) => mock("event_create_response", (r) => ({ ...r, ...body, status: r.status })),
      updateEvent: (id, body) => mock("event_detail", (e) => ({ ...e, ...body, event_id: id })),
      approveEvent: (id) => mock("event_detail", (e) => ({ ...e, event_id: id, status: "approuve" })),
      rejectEvent: (id) => mock("event_detail", (e) => ({ ...e, event_id: id, status: "rejete" })),
      getPendingEvents: () => mock("events_pending", (events) => events.filter((e) => canMockValidate(mockUser(), e))),
      getApprovalPreview: (id) =>
        mock("events_pending", (events) => {
          const user = mockUser();
          if (!user) throw new ApiError(401);
          const event = events.find((e) => e.event_id === id);
          if (!event || (user.role !== "central_admin" && user.bank_id !== event.bank_id)) throw new ApiError(404);
          if (!canMockValidate(user, event)) throw new ApiError(403);

          // The existing single-event fixture compares bank totals for the demo ticketing event.
          const { as_of, points: fixture } = MOCKS.forecasts_scenario;
          const hours = fixture.filter(({ ts }) => event.start.slice(0, 13) <= ts.slice(0, 13)
            && ts.slice(0, 13) <= event.end.slice(0, 13));
          const window = hours.length ? [hours[0].ts, hours.at(-1).ts] : null;
          const hasFixture = window && id === MOCKS.event_detail.event_id;
          const points = hasFixture ? fixture.map(({ ts, lead, yhat, scenario_yhat }) => ({
            ts, lead, yhat, scenario_yhat: scenario_yhat ?? yhat,
          })) : [];
          return {
            as_of, bank_id: event.bank_id, window, phases: hasFixture ? { during: window } : {},
            fallback: false, points,
            channels: hasFixture ? MOCKS.meta.channels : [],
          };
        }),
      getCalendarWhatIf: (id, params) => mock("events", (events) => mockCalendarWhatIf(events, id, params)),
      getEventHistory: () => mock("event_history"),

      // alerts
      getAlerts: (params = {}) =>
        mock("alerts", (all) =>
          all.filter((a) =>
            ["bank_id", "status", "priority", "horizon"].every((k) => !params[k] || a[k] === params[k]),
          ),
        ),
      ackAlert: (id, comment) =>
        mock("alerts", (all) => ({
          ...all.find((a) => a.alert_id === id),
          status: "prise_en_compte",
          ack_comment: comment,
          ack_by: mockUser()?.user_id ?? null,
        })),

      // admin, audit, model
      getUsers: () => mock("admin_users"),
      createUser: (body) => mock("admin_users", () => ({ ...body, active: true })),
      updateUser: (id, body) => mock("admin_users", (all) => ({ ...all.find((u) => u.user_id === id), ...body })),
      getCategories: () => mock("admin_categories"),
      createCategory: (body) => mock("admin_categories", () => body),
      getValidationRules: () => mock("admin_validation_rules"),
      putValidationRules: (rules) => mock("admin_validation_rules", () => rules),
      getAlertRules: () => mock("admin_alert_rules"),
      putAlertRules: (rules) => mock("admin_alert_rules", () => rules),
      getAudit: () => mock("audit"),
      getModelMetrics: () => mock("model_metrics"),
      getWall: () => mock("wall"),
    }
  : {
      // auth
      login: (user_id, password) => http("POST", "/auth/login", { body: { user_id, password } }),
      me: () => http("GET", "/auth/me"),
      getDemoAccounts: () => http("GET", "/auth/demo-accounts"),

      // reference data
      getMeta: () => http("GET", "/meta"),
      getBanks: () => http("GET", "/banks"),
      getAssistantStatus: () => http("GET", "/assistant/status"),
      askAssistant: (body) => http("POST", "/assistant/ask", { body }),

      // history + forecasts. params: { bank_id, channel, start, end, freq } / { bank_id, channel, horizon, as_of, scenario }
      getHistory: (params) => http("GET", "/history", { params }),
      getForecast: (params) => http("GET", "/forecasts", { params }),
      getForecastSummary: (params) => http("GET", "/forecasts/summary", { params }),
      // Smart Window Advisor. params: { category, channels: "GAB,TPE", duration_hours, start?, bank_id? }
      getWindowAdvice: (params) => http("GET", "/forecasts/windows", { params }),
      // Pics inexpliqués. params: { bank_id?, status? }
      getDeviations: (params) => http("GET", "/deviations", { params }),
      dismissDeviation: (id, comment) => http("POST", `/deviations/${encodeURIComponent(id)}/dismiss`, { body: { comment } }),
      runForecast: (body = {}) => http("POST", "/forecasts/run", { body }),

      // events
      getEvents: (params) => http("GET", "/events", { params }),
      getEvent: (id) => http("GET", `/events/${encodeURIComponent(id)}`),
      createEvent: (body) => http("POST", "/events", { body }),
      updateEvent: (id, body) => http("PATCH", `/events/${encodeURIComponent(id)}`, { body }),
      approveEvent: (id, comment) =>
        http("POST", `/events/${encodeURIComponent(id)}/approve`, { body: comment ? { comment } : {} }),
      rejectEvent: (id, comment) => http("POST", `/events/${encodeURIComponent(id)}/reject`, { body: { comment } }),
      getPendingEvents: () => http("GET", "/events/pending"),
      getApprovalPreview: (id, params) => http("GET", `/events/${encodeURIComponent(id)}/approval-preview`, { params }),
      getCalendarWhatIf: (id, params) => http("GET", `/events/${encodeURIComponent(id)}/what-if`, { params }),
      getEventHistory: (id) => http("GET", `/events/${encodeURIComponent(id)}/history`),

      // alerts
      getAlerts: (params) => http("GET", "/alerts", { params }),
      ackAlert: (id, comment) => http("POST", `/alerts/${encodeURIComponent(id)}/ack`, { body: { comment } }),

      // admin (central admin only — the server answers 403 to everyone else)
      getUsers: () => http("GET", "/admin/users"),
      createUser: (body) => http("POST", "/admin/users", { body }),
      updateUser: (id, body) => http("PATCH", `/admin/users/${encodeURIComponent(id)}`, { body }),
      getCategories: () => http("GET", "/admin/categories"),
      createCategory: (body) => http("POST", "/admin/categories", { body }),
      getValidationRules: () => http("GET", "/admin/validation-rules"),
      putValidationRules: (rules) => http("PUT", "/admin/validation-rules", { body: rules }),
      getAlertRules: () => http("GET", "/admin/alert-rules"),
      putAlertRules: (rules) => http("PUT", "/admin/alert-rules", { body: rules }),

      // audit + model
      getAudit: (params) => http("GET", "/audit", { params }),
      getModelMetrics: () => http("GET", "/model/metrics"),
      getWall: () => http("GET", "/wall"), // P3, not built on the backend yet
    };
