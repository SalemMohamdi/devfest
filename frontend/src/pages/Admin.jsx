// Admin (DO-7): central admin only. Four tabs on the BE-9 routes:
//   - Seuils d'alerte: edit the peak rules, save, then run a forecast and see how many alerts it makes
//   - Règles de validation: which declarations publish without a human check, and who validates the others
//   - Catégories: list + add (with the effect group the model uses)
//   - Comptes: list, add, activate / deactivate (no delete: accounts stay in the audit trail)
// The server checks every rule again and audits every change: this page only shows its answers.
import { useEffect, useState } from "react";
import {
  Alert, Button, Card, Group, Loader, NumberInput, Select, Stack, Switch, Table, Tabs, Text,
  TextInput,
} from "@mantine/core";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { fr, label } from "../i18n/fr.js";
import PageHeader from "../components/PageHeader.jsx";

const CHANNELS = ["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"];
const BANKS = ["BNK_01", "BNK_02", "BNK_03", "BNK_04", "BNK_05"];
const IMPACTS = ["faible", "moyen", "eleve"];
const ROLES = ["central_admin", "bank_admin", "bank_user"];
// Who may validate, per visibility (same rule as the server, backend/app/routers/admin.py VALIDATORS)
const VALIDATORS = {
  publie_immediatement: ["central_admin"],
  soumis_validation: ["central_admin"],
  organisation_uniquement: ["bank_admin", "central_admin"],
};
const ALL = "__all__"; // Select value for "Tous" (null in the API)
const NEVER = "__never__";

/** Small helper: { busy, error, ok, run(fn) } for one save button. */
function useAction() {
  const [state, setState] = useState({ busy: false, error: null, ok: null });
  const run = async (fn, okText = fr.admin.saved) => {
    setState({ busy: true, error: null, ok: null });
    try {
      const out = await fn();
      setState({ busy: false, error: null, ok: typeof okText === "function" ? okText(out) : okText });
      return out;
    } catch (err) {
      setState({ busy: false, error: err.message, ok: null });
      return null;
    }
  };
  return { ...state, run };
}

function Feedback({ action }) {
  if (action.error) return <Alert color="red">{action.error}</Alert>;
  if (action.ok) return <Alert color="green">{action.ok}</Alert>;
  return null;
}

// ---------------------------------------------------------------- alert rules
function AlertRulesTab() {
  const [rules, setRules] = useState(null);
  const save = useAction();
  const rerun = useAction();

  useEffect(() => {
    api.getAlertRules().then(setRules).catch((e) => save.run(() => Promise.reject(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!rules) return <Loader m="md" />;
  const set = (i, patch) => setRules(rules.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const isDefault = (r) => !r.bank_id && !r.channel;

  return (
    <Stack>
      <Text size="sm" c="dimmed">
        {fr.admin.specificRuleHelp} {fr.admin.rerunHelp}
      </Text>
      <Table.ScrollContainer minWidth={900}>
        <Table verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{fr.filters.bank}</Table.Th>
              <Table.Th>{fr.filters.channel}</Table.Th>
              <Table.Th>{fr.admin.pctIncrease}</Table.Th>
              <Table.Th>{fr.admin.minVolume}</Table.Th>
              <Table.Th>{fr.admin.absThreshold}</Table.Th>
              <Table.Th>{fr.admin.capacityPct}</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rules.map((r, i) => (
              <Table.Tr key={r.id ?? `new-${i}`}>
                {isDefault(r) ? (
                  <Table.Td colSpan={2}>
                    <Text size="sm" fw={600}>
                      {fr.admin.defaultRule}
                    </Text>
                  </Table.Td>
                ) : (
                  <>
                    <Table.Td>
                      <Select
                        size="xs"
                        w={120}
                        value={r.bank_id ?? ALL}
                        data={[{ value: ALL, label: fr.filters.all }, ...BANKS]}
                        onChange={(v) => set(i, { bank_id: v === ALL ? null : v })}
                      />
                    </Table.Td>
                    <Table.Td>
                      <Select
                        size="xs"
                        w={140}
                        value={r.channel ?? ALL}
                        data={[{ value: ALL, label: fr.filters.all }, ...CHANNELS.map((c) => ({ value: c, label: label("channels", c) }))]}
                        onChange={(v) => set(i, { channel: v === ALL ? null : v })}
                      />
                    </Table.Td>
                  </>
                )}
                <Table.Td>
                  <NumberInput size="xs" w={90} min={1} max={1000} value={r.pct_increase}
                    onChange={(v) => set(i, { pct_increase: Number(v) })} />
                </Table.Td>
                <Table.Td>
                  <NumberInput size="xs" w={100} min={0} value={r.min_volume}
                    onChange={(v) => set(i, { min_volume: Number(v) })} />
                </Table.Td>
                <Table.Td>
                  <NumberInput size="xs" w={110} min={1} value={r.abs_threshold ?? ""} placeholder={fr.common.none}
                    onChange={(v) => set(i, { abs_threshold: v === "" ? null : Number(v) })} />
                </Table.Td>
                <Table.Td>
                  <NumberInput size="xs" w={90} min={1} max={200} value={r.capacity_pct}
                    onChange={(v) => set(i, { capacity_pct: Number(v) })} />
                </Table.Td>
                <Table.Td>
                  {!isDefault(r) && (
                    <Button size="xs" variant="subtle" color="red" onClick={() => setRules(rules.filter((_, j) => j !== i))}>
                      {fr.admin.removeRule}
                    </Button>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      <Group>
        <Button
          variant="default"
          size="xs"
          onClick={() =>
            setRules([...rules, { id: null, bank_id: "BNK_01", channel: null, pct_increase: 30, min_volume: 100, abs_threshold: null, capacity_pct: 85 }])
          }
        >
          {fr.admin.addRule}
        </Button>
        <Button
          loading={save.busy}
          onClick={async () => {
            const out = await save.run(() => api.putAlertRules(rules));
            if (out) setRules(out);
          }}
        >
          {fr.admin.save}
        </Button>
        <Button
          variant="light"
          loading={rerun.busy}
          onClick={() => rerun.run(() => api.runForecast({}), (out) => fr.admin.alertsCreated(out?.alerts_created ?? 0))}
        >
          {fr.forecast.run}
        </Button>
      </Group>
      <Feedback action={save} />
      <Feedback action={rerun} />
    </Stack>
  );
}

// ---------------------------------------------------------------- validation rules
function ValidationRulesTab() {
  const [rules, setRules] = useState(null);
  const save = useAction();

  useEffect(() => {
    api.getValidationRules().then(setRules).catch((e) => save.run(() => Promise.reject(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!rules) return <Loader m="md" />;
  const set = (id, patch) => setRules(rules.map((r) => (r.id === id ? { ...r, ...patch } : r)));

  return (
    <Stack>
      <Table verticalSpacing="xs">
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{fr.admin.role}</Table.Th>
            <Table.Th>{fr.eventForm.fields.visibility}</Table.Th>
            <Table.Th>{fr.admin.maxImpactAuto}</Table.Th>
            <Table.Th>{fr.admin.validator}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rules.map((r) => {
            const humanOnly = r.visibility === "soumis_validation";
            return (
              <Table.Tr key={r.id}>
                <Table.Td>{label("roles", r.role)}</Table.Td>
                <Table.Td>{label("visibility", r.visibility)}</Table.Td>
                <Table.Td>
                  {humanOnly ? (
                    <Text size="sm" c="dimmed">
                      {fr.admin.humanOnly}
                    </Text>
                  ) : (
                    <Select
                      size="xs"
                      w={220}
                      value={r.max_impact_auto ?? NEVER}
                      data={[{ value: NEVER, label: fr.admin.never }, ...IMPACTS.map((x) => ({ value: x, label: label("impact", x) }))]}
                      onChange={(v) => set(r.id, { max_impact_auto: v === NEVER ? null : v })}
                    />
                  )}
                </Table.Td>
                <Table.Td>
                  <Select
                    size="xs"
                    w={200}
                    value={r.validator_role}
                    data={(VALIDATORS[r.visibility] ?? ["central_admin"]).map((x) => ({ value: x, label: label("roles", x) }))}
                    onChange={(v) => set(r.id, { validator_role: v })}
                  />
                </Table.Td>
              </Table.Tr>
            );
          })}
        </Table.Tbody>
      </Table>
      <Group>
        <Button
          loading={save.busy}
          onClick={async () => {
            const out = await save.run(() => api.putValidationRules(rules));
            if (out) setRules(out);
          }}
        >
          {fr.admin.save}
        </Button>
      </Group>
      <Feedback action={save} />
    </Stack>
  );
}

// ---------------------------------------------------------------- categories
function CategoriesTab() {
  const [cats, setCats] = useState(null);
  const [form, setForm] = useState({ label_fr: "", effect_group: "declared_uplift", source: "declared" });
  const save = useAction();
  const sourceLabel = (s) => (s === "calendar" ? fr.audit.entityTypes.calendar_event : fr.audit.entityTypes.declared_event);
  const groups = Object.keys(fr.admin.effectGroups);

  useEffect(() => {
    api.getCategories().then(setCats).catch((e) => save.run(() => Promise.reject(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!cats) return <Loader m="md" />;
  return (
    <Stack>
      <Table striped verticalSpacing="xs">
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{fr.admin.label}</Table.Th>
            <Table.Th>{fr.admin.source}</Table.Th>
            <Table.Th>{fr.admin.effectGroup}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {cats.map((c) => (
            <Table.Tr key={c.code}>
              <Table.Td>{c.label_fr}</Table.Td>
              <Table.Td>{sourceLabel(c.source)}</Table.Td>
              <Table.Td>{fr.admin.effectGroups[c.effect_group] ?? c.effect_group}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>

      <Card withBorder radius="md" padding="sm">
        <Text fw={600} size="sm" mb="xs">
          {fr.admin.addCategory}
        </Text>
        <Group align="flex-end">
          <TextInput label={fr.admin.label} w={260} value={form.label_fr}
            onChange={(e) => setForm({ ...form, label_fr: e.currentTarget.value })} />
          <Select
            label={fr.admin.source}
            w={220}
            value={form.source}
            data={["declared", "calendar"].map((s) => ({ value: s, label: sourceLabel(s) }))}
            onChange={(v) => setForm({ ...form, source: v })}
          />
          <Select
            label={fr.admin.effectGroup}
            w={260}
            value={form.effect_group}
            data={groups.map((g) => ({ value: g, label: fr.admin.effectGroups[g] }))}
            onChange={(v) => setForm({ ...form, effect_group: v })}
          />
          <Button
            loading={save.busy}
            disabled={form.label_fr.trim().length < 2}
            onClick={async () => {
              const out = await save.run(() => api.createCategory({ ...form, label_fr: form.label_fr.trim() }));
              if (out) {
                setCats([...cats, out]);
                setForm({ ...form, label_fr: "" });
              }
            }}
          >
            {fr.admin.save}
          </Button>
        </Group>
      </Card>
      <Feedback action={save} />
    </Stack>
  );
}

// ---------------------------------------------------------------- users
function UsersTab() {
  const { user: me } = useAuth();
  const [users, setUsers] = useState(null);
  const empty = { user_id: "USR_", full_name: "", email: "", role: "bank_user", bank_id: "BNK_01" };
  const [form, setForm] = useState(empty);
  const save = useAction();

  useEffect(() => {
    api.getUsers().then(setUsers).catch((e) => save.run(() => Promise.reject(e)));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!users) return <Loader m="md" />;
  const toggle = async (u, active) => {
    const out = await save.run(() => api.updateUser(u.user_id, { active }));
    if (out) setUsers(users.map((x) => (x.user_id === u.user_id ? out : x)));
  };

  return (
    <Stack>
      <Table striped verticalSpacing="xs">
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{fr.auth.user}</Table.Th>
            <Table.Th>{fr.admin.fullName}</Table.Th>
            <Table.Th>{fr.admin.role}</Table.Th>
            <Table.Th>{fr.filters.bank}</Table.Th>
            <Table.Th>{fr.admin.email}</Table.Th>
            <Table.Th>{fr.admin.active}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {users.map((u) => (
            <Table.Tr key={u.user_id}>
              <Table.Td>{u.user_id}</Table.Td>
              <Table.Td>{u.full_name}</Table.Td>
              <Table.Td>{label("roles", u.role)}</Table.Td>
              <Table.Td>{u.bank_id ?? fr.common.none}</Table.Td>
              <Table.Td>{u.email}</Table.Td>
              <Table.Td>
                <Switch
                  checked={u.active}
                  disabled={u.user_id === me.user_id}
                  title={u.user_id === me.user_id ? fr.admin.selfLocked : undefined}
                  onChange={(e) => toggle(u, e.currentTarget.checked)}
                />
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>

      <Card withBorder radius="md" padding="sm">
        <Text fw={600} size="sm">
          {fr.admin.addUser}
        </Text>
        <Text size="xs" c="dimmed" mb="xs">
          {fr.admin.newUserHelp}
        </Text>
        <Group align="flex-end">
          <TextInput label={fr.auth.user} w={150} value={form.user_id}
            onChange={(e) => setForm({ ...form, user_id: e.currentTarget.value.toUpperCase() })} />
          <TextInput label={fr.admin.fullName} w={200} value={form.full_name}
            onChange={(e) => setForm({ ...form, full_name: e.currentTarget.value })} />
          <TextInput label={fr.admin.email} w={220} value={form.email}
            onChange={(e) => setForm({ ...form, email: e.currentTarget.value })} />
          <Select
            label={fr.admin.role}
            w={200}
            value={form.role}
            data={ROLES.map((r) => ({ value: r, label: label("roles", r) }))}
            onChange={(v) => setForm({ ...form, role: v, bank_id: v === "central_admin" ? null : form.bank_id ?? "BNK_01" })}
          />
          <Select
            label={fr.filters.bank}
            w={120}
            value={form.bank_id}
            disabled={form.role === "central_admin"}
            data={BANKS}
            onChange={(v) => setForm({ ...form, bank_id: v })}
          />
          <Button
            loading={save.busy}
            onClick={async () => {
              const out = await save.run(() => api.createUser(form));
              if (out) {
                setUsers([...users, out]);
                setForm(empty);
              }
            }}
          >
            {fr.admin.save}
          </Button>
        </Group>
      </Card>
      <Feedback action={save} />
    </Stack>
  );
}

export default function Admin() {
  return (
    <Stack gap="md">
      <PageHeader title={fr.admin.title} />
      <Tabs defaultValue="alertRules" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="alertRules">{fr.admin.alertRules}</Tabs.Tab>
          <Tabs.Tab value="validationRules">{fr.admin.validationRules}</Tabs.Tab>
          <Tabs.Tab value="categories">{fr.admin.categories}</Tabs.Tab>
          <Tabs.Tab value="users">{fr.admin.users}</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="alertRules" pt="md"><AlertRulesTab /></Tabs.Panel>
        <Tabs.Panel value="validationRules" pt="md"><ValidationRulesTab /></Tabs.Panel>
        <Tabs.Panel value="categories" pt="md"><CategoriesTab /></Tabs.Panel>
        <Tabs.Panel value="users" pt="md"><UsersTab /></Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
