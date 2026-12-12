// useOperationalData — everything the dashboard (and the wall screen) needs, in one place.
//   bankId : "ALL" (central admin, consolidated) | a bank id | undefined (bank roles: the server uses their own bank)
//   channel: "ALL" | "TPE" | …   hours: 24 | 168 (how much history to show before "now")
//   asOf   : optional forecast origin "…+01:00" (replay mode); empty = the demo clock from /meta
// Scope is enforced by the server (scope.py): this hook never filters banks on its own.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client.js";
import { addDays } from "../utils/time.js";

export default function useOperationalData({ bankId, channel = "ALL", hours = 168, scenario = false, refreshMs = 0,
                                             asOf: origin = null }) {
  const [meta, setMeta] = useState(null);
  const [banks, setBanks] = useState([]);
  const [data, setData] = useState({ history: null, forecast: null, alerts: [], events: [] });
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
    const asOf = origin || meta.as_of;
    const scopedBank = bankId && bankId !== "ALL" ? bankId : undefined; // alerts/events: all banks in scope
    setLoading(true);
    setError(null);
    // Forecast first: when no run exists yet, GET /forecasts creates it together with its alerts,
    // so the alerts must be read after it (otherwise the first load shows no alert).
    Promise.all([
      api.getHistory({ bank_id: bankId, channel, start: addDays(asOf, hours === 24 ? -2 : -7), end: asOf, freq: "hour" }),
      api.getForecast({ bank_id: bankId, channel, horizon: 168, scenario, ...(origin ? { as_of: origin } : {}) }),
    ])
      .then(([history, forecast]) =>
        Promise.all([api.getAlerts({ bank_id: scopedBank }), api.getEvents({ start: asOf, end: addDays(asOf, 8) })]).then(
          ([alerts, events]) => ({ history, forecast, alerts, events }),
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
  }, [meta, bankId, channel, hours, scenario, origin, reloadKey]);

  useEffect(() => {
    if (!refreshMs) return undefined;
    const id = setInterval(reload, refreshMs);
    return () => clearInterval(id);
  }, [refreshMs, reload]);

  return { meta, banks, ...data, loading, error, reload };
}
