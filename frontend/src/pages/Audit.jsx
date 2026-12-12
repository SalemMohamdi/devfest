// Audit page (DO-5, owner: M4). Read-only view of the append-only audit log.
// Uses from api/client.js (M3): api.getAudit(params)  -> GET /api/audit?entity_id&actor&action&start&end
// Access: central admin (all) and bank admin (own bank's entities). Others get 403 from the server.
import { useEffect, useMemo, useState } from "react";
import { Alert, Button, Center, Loader, Stack, Table, Text } from "@mantine/core";
import { api } from "../api/client.js";
import { fmtDateTime, fr } from "../i18n/fr.js";
import EmptyState from "../components/EmptyState.jsx";
import FilterBar, { FilterSelect, FilterText, countActive } from "../components/FilterBar.jsx";
import Icon from "../components/Icon.jsx";
import ListPagination from "../components/ListPagination.jsx";
import PageHeader from "../components/PageHeader.jsx";
import { modelName } from "../utils/ops.js";

const PAGE_SIZE = 25;
const ACTION_COLOR = { CREATE: "blue", APPROVE: "green", REJECT: "red", CONFIRM_LUNAR: "teal", ACK: "grape", FORECAST_RUN: "gray" };
const ISO_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;

/** Show stored codes/dates in French: "approuve" -> "Approuvé", ISO date -> "05/11/2026 10:00". */
function pretty(value) {
  if (value == null || value === "") return fr.common.none;
  if (ISO_RE.test(value)) return fmtDateTime(value);
  return fr.eventStatus[value] ?? fr.impact[value] ?? fr.visibility[value] ?? fr.alert.status[value]
    ?? fr.deviations.status[value] ?? fr.roles[value] ?? value;
}

/** Forecast runs store a technical line ("auto (DEC_0051 : APPROVE) as_of=... banks=... model=... alerts=2"): show it in plain French. */
function runComment(text) {
  const get = (key) => text.match(new RegExp(`${key}=(\\S+)`))?.[1];
  if (!get("as_of")) return text;
  const cause = text.match(/^auto \((.*)\) as_of=/)?.[1];
  return fr.audit.run({
    cause: cause?.replace(/ : ([A-Z_]+)$/, (_, action) => ` : ${(fr.audit.actions[action] ?? action).toLowerCase()}`),
    asOf: fmtDateTime(get("as_of")), banks: get("banks")?.replaceAll(",", ", "), model: modelName(get("model")), alerts: Number(get("alerts") ?? 0),
  });
}

const EMPTY = { entity_id: "", actor: "", action: null, start: "", end: "" };

export default function AuditPage() {
  const [rows, setRows] = useState([]);
  const [filters, setFilters] = useState(EMPTY);
  const [applied, setApplied] = useState(EMPTY);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    const params = Object.fromEntries(Object.entries(applied).filter(([, v]) => v));
    // dates from <input type="date"> -> full ISO with the fixed Algiers offset
    if (params.start) params.start = `${params.start}T00:00:00+01:00`;
    if (params.end) params.end = `${params.end}T23:59:59+01:00`;
    api.getAudit(params)
      .then((r) => { setRows(r); setPage(1); })
      .catch((e) => setError(fr.errors[e?.status] ?? fr.errors.network))
      .finally(() => setLoading(false));
  }, [applied]);

  // Local filtering too (mocks ignore params). String comparison works: all timestamps are ISO "+01:00".
  const shown = useMemo(() => {
    const f = applied;
    return rows.filter((r) =>
      (!f.entity_id || r.entity_id.toLowerCase().includes(f.entity_id.toLowerCase())) &&
      (!f.actor || r.actor_user_id.toLowerCase().includes(f.actor.toLowerCase())) &&
      (!f.action || r.action === f.action) &&
      (!f.start || r.action_timestamp.slice(0, 10) >= f.start) &&
      (!f.end || r.action_timestamp.slice(0, 10) <= f.end))
      .sort((a, b) => b.action_timestamp.localeCompare(a.action_timestamp) || b.audit_id.localeCompare(a.audit_id));
  }, [rows, applied]);

  const pageRows = shown.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const set = (k) => (v) => setFilters((f) => ({ ...f, [k]: v?.currentTarget ? v.currentTarget.value : v }));
  const applyOnEnter = (e) => e.key === "Enter" && setApplied(filters);
  const filterEntity = (id) => { const f = { ...EMPTY, entity_id: id }; setFilters(f); setApplied(f); };

  return (
    <Stack gap="md">
      <div>
        <PageHeader title={fr.audit.title} subtitle={fr.audit.appendOnly} />
      </div>

      {/* Text and date fields are applied with "Filtrer" (or Enter); the action list applies at once. */}
      <FilterBar active={countActive(applied)} onReset={() => { setFilters(EMPTY); setApplied(EMPTY); }}
                 summary={fr.audit.count(shown.length)}
                 actions={<Button size="xs" onClick={() => setApplied(filters)} leftSection={<Icon name="search" size={14} />}>
                   {fr.audit.apply}
                 </Button>}>
        <FilterText label={fr.audit.columns.entity_id} placeholder="DEC_0051" value={filters.entity_id}
                    onChange={set("entity_id")} onKeyDown={applyOnEnter} />
        <FilterText label={fr.audit.columns.actor_user_id} placeholder="USR_ADM_00" value={filters.actor}
                    onChange={set("actor")} onKeyDown={applyOnEnter} />
        <FilterSelect label={fr.audit.columns.action} data={Object.entries(fr.audit.actions).map(([value, label]) => ({ value, label }))}
                      value={filters.action} onChange={(v) => { const f = { ...filters, action: v }; setFilters(f); setApplied(f); }} />
        <FilterText type="date" label={fr.audit.from} value={filters.start} onChange={set("start")} onKeyDown={applyOnEnter} />
        <FilterText type="date" label={fr.audit.to} value={filters.end} onChange={set("end")} onKeyDown={applyOnEnter} />
      </FilterBar>

      {error && <Alert color="red">{error}</Alert>}

      {loading ? <Center py="xl"><Loader /></Center> : shown.length === 0 ? <EmptyState icon="list" text={fr.audit.empty} /> : (
        <>
          <Table.ScrollContainer minWidth={900}>
            <Table striped highlightOnHover verticalSpacing="xs" fz="sm">
              <Table.Thead>
                <Table.Tr>
                  {["action_timestamp", "actor_user_id", "action", "entity_id", "field_changed"].map((c) => (
                    <Table.Th key={c}>{fr.audit.columns[c]}</Table.Th>
                  ))}
                  <Table.Th>{fr.audit.columns.old_value} → {fr.audit.columns.new_value}</Table.Th>
                  <Table.Th>{fr.audit.columns.comment}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {pageRows.map((r) => (
                  <Table.Tr key={r.audit_id}>
                    <Table.Td style={{ whiteSpace: "nowrap" }}>{fmtDateTime(r.action_timestamp)}</Table.Td>
                    <Table.Td>{r.actor_user_id}</Table.Td>
                    <Table.Td style={{ whiteSpace: "nowrap" }}>
                      <Text size="sm" fw={600} c={`${ACTION_COLOR[r.action] ?? "orange"}.7`}>
                        {fr.audit.actions[r.action] ?? r.action}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Button variant="transparent" size="compact-sm" px={0} onClick={() => filterEntity(r.entity_id)}
                              title={fr.audit.entityTypes[r.entity_type] ?? r.entity_type}>
                        {r.entity_id}
                      </Button>
                    </Table.Td>
                    <Table.Td>{fr.audit.fields[r.field_changed] ?? r.field_changed}</Table.Td>
                    <Table.Td style={{ whiteSpace: "nowrap" }}>
                      <Text span c="dimmed" size="sm">{pretty(r.old_value)}</Text> → <b>{pretty(r.new_value)}</b>
                    </Table.Td>
                    <Table.Td>{r.action === "FORECAST_RUN" && r.comment ? runComment(r.comment) : r.comment}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
          <ListPagination total={shown.length} page={page} pageSize={PAGE_SIZE} onChange={setPage} />
        </>
      )}
    </Stack>
  );
}
