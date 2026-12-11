// Audit page (DO-5, owner: M4). Read-only view of the append-only audit log.
// Uses from api/client.js (M3): api.getAudit(params)  -> GET /api/audit?entity_id&actor&action&start&end
// Access: central admin (all) and bank admin (own bank's entities). Others get 403 from the server.
import { useEffect, useMemo, useState } from "react";
import { Alert, Button, Group, Loader, Pagination, Select, Stack, Table, Text, TextInput } from "@mantine/core";
import { api } from "../api/client.js";
import { fmtDateTime, fr } from "../i18n/fr.js";
import PageHeader from "../components/PageHeader.jsx";

const PAGE_SIZE = 25;
const ACTION_COLOR = { CREATE: "blue", APPROVE: "green", REJECT: "red", CONFIRM_LUNAR: "teal", ACK: "grape", FORECAST_RUN: "gray" };
const ISO_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;

/** Show stored codes/dates in French: "approuve" -> "Approuvé", ISO date -> "05/11/2026 10:00". */
function pretty(value) {
  if (value == null || value === "") return fr.common.none;
  if (ISO_RE.test(value)) return fmtDateTime(value);
  return fr.eventStatus[value] ?? fr.impact[value] ?? fr.visibility[value] ?? value;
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
  const filterEntity = (id) => { const f = { ...EMPTY, entity_id: id }; setFilters(f); setApplied(f); };

  return (
    <Stack gap="md">
      <div>
        <PageHeader title={fr.audit.title} subtitle={fr.audit.appendOnly} />
      </div>

      <Group align="flex-end" gap="sm">
        <TextInput label={fr.audit.columns.entity_id} placeholder="DEC_0051" w={140}
                   value={filters.entity_id} onChange={set("entity_id")} />
        <TextInput label={fr.audit.columns.actor_user_id} placeholder="USR_ADM_00" w={150}
                   value={filters.actor} onChange={set("actor")} />
        <Select label={fr.audit.columns.action} placeholder={fr.filters.all} clearable w={220}
                data={Object.entries(fr.audit.actions).map(([value, label]) => ({ value, label }))}
                value={filters.action} onChange={set("action")} />
        <TextInput type="date" label={fr.audit.from} w={150} value={filters.start} onChange={set("start")} />
        <TextInput type="date" label={fr.audit.to} w={150} value={filters.end} onChange={set("end")} />
        <Button onClick={() => setApplied(filters)}>{fr.audit.apply}</Button>
        <Button variant="subtle" onClick={() => { setFilters(EMPTY); setApplied(EMPTY); }}>{fr.filters.reset}</Button>
        <Text size="sm" c="dimmed" ml="auto">{fr.audit.count(shown.length)}</Text>
      </Group>

      {error && <Alert color="red">{error}</Alert>}

      {loading ? <Loader /> : shown.length === 0 ? <Text c="dimmed">{fr.audit.empty}</Text> : (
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
                    <Table.Td>{r.field_changed}</Table.Td>
                    <Table.Td style={{ whiteSpace: "nowrap" }}>
                      <Text span c="dimmed" size="sm">{pretty(r.old_value)}</Text> → <b>{pretty(r.new_value)}</b>
                    </Table.Td>
                    <Table.Td>{r.comment}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
          {shown.length > PAGE_SIZE && (
            <Pagination total={Math.ceil(shown.length / PAGE_SIZE)} value={page} onChange={setPage} />
          )}
        </>
      )}
    </Stack>
  );
}
