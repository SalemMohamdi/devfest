// useOperationalData — everything the dashboard (and the wall screen) needs, in one place.
//   bankId : "ALL" (central admin, consolidated) | a bank id | undefined (bank roles: the server uses their own bank)
//   channel: "ALL" | "TPE" | …   hours: 24 | 168 (how much history to show before "now")
// Scope is enforced by the server (scope.py): this hook never filters banks on its own.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client.js";
import { addDays, addHours, forecastStartParams } from "../utils/time.js";

const EMPTY_DATA = { history: null, forecast: null, alerts: [], events: [] };

export default function useOperationalData({ bankId, channel = "ALL", hours = 168, scenario = false, startAt = "", refreshMs = 0 }) {
  const [meta, setMeta] = useState(null);
  const [banks, setBanks] = useState([]);
  const [data, setData] = useState({ ...EMPTY_DATA, startAt: "" });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  useEffect(() => {
    Promise.all([api.getMeta(), api.getBanks()])
      .then(([m, b]) => {
        setMeta(m);
        setBanks(b);
      })
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    if (!meta) return;
    let cancelled = false;
    const asOf = startAt ? addHours(startAt, -1) : meta.as_of;
    const history = asOf <= meta.as_of
      ? api.getHistory({ bank_id: bankId, channel, start: addDays(asOf, hours === 24 ? -2 : -7), end: asOf, freq: "hour" })
      : Promise.resolve(null);
    const scopedBank = bankId && bankId !== "ALL" ? bankId : undefined; // alerts/events: all banks in scope
    setLoading(true);
    setError(null);
    // Forecast first: when no run exists yet, GET /forecasts creates it together with its alerts,
    // so the alerts must be read after it (otherwise the first load shows no alert).
    Promise.all([
      history,
      api.getForecast({ bank_id: bankId, channel, horizon: 168, scenario, ...forecastStartParams(startAt) }),
    ])
      .then(([history, forecast]) =>
        Promise.all([api.getAlerts({ bank_id: scopedBank }), api.getEvents({ start: asOf, end: addHours(asOf, hours) })]).then(
          ([alerts, events]) => ({ history, forecast, alerts, events, startAt }),
        ),
      )
      .then((next) => {
        if (!cancelled) setData(next);
      })
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [meta, bankId, channel, hours, scenario, startAt, reloadKey]);

  useEffect(() => {
    if (!refreshMs) return undefined;
    const id = setInterval(reload, refreshMs);
    return () => clearInterval(id);
  }, [refreshMs, reload]);

  return { meta, banks, ...(data.startAt === startAt ? data : EMPTY_DATA), loading, error, reload };
}
