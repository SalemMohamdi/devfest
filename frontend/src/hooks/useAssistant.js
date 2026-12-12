// useAssistant — the assistant's conversation, kept in Layout so the floating panel and the full page
// (/assistant) show the same one, and it survives moving between pages. It is gone after logout.
//   enabled: load the assistant's status only when it is first shown (and again if it was not ready).
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client.js";

export default function useAssistant(user, enabled) {
  const [bank, setBank] = useState(user.bank_id ?? "ALL");
  const [channel, setChannel] = useState("ALL");
  const [config, setConfig] = useState(null);
  const [configError, setConfigError] = useState(null);
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState([]);
  const [busy, setBusy] = useState(false);
  const ready = config?.status === "ready";
  const reference = [...turns].reverse().find((turn) => turn.reply?.reference)?.reply.reference;

  useEffect(() => {
    if (!enabled || ready) return undefined;
    let active = true;
    setConfigError(null);
    Promise.all([api.getAssistantStatus(), api.getBanks(), api.getMeta()])
      .then(([status, banks, meta]) => active && setConfig({ ...status, banks, meta }))
      .catch((err) => active && setConfigError(err.message));
    return () => { active = false; };
  }, [enabled]); // eslint-disable-line react-hooks/exhaustive-deps

  async function ask(value) {
    const text = value.trim();
    if (!text || busy || !ready) return;
    setQuestion("");
    setBusy(true);
    setTurns((previous) => [...previous, { text }]);
    try {
      const reply = await api.askAssistant({ question: text, bank_id: bank, channel, reference });
      setTurns((previous) => [...previous.slice(0, -1), { text, reply }]);
    } catch (err) {
      setTurns((previous) => [...previous.slice(0, -1), { text, error: err.message }]);
      setQuestion(text);
    } finally {
      setBusy(false);
    }
  }

  const reset = useCallback(() => { setTurns([]); setQuestion(""); }, []);

  return { user, bank, setBank, channel, setChannel, config, configError, ready, question, setQuestion, turns, busy, ask, reset };
}
