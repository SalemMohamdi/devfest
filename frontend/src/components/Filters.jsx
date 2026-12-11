// Filters — dashboard selection: bank (central admin only), channel, history period, event category.
// value = { bank_id, channel, days, category }. The server decides what each user may see:
// the bank list only offers banks returned by GET /banks (already filtered by scope.py).
import { Button, Group, Select } from "@mantine/core";
import { fr, label } from "../i18n/fr.js";
import { addDays } from "../utils/time.js";

export const CHANNELS = ["ALL", "TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"];
export const PERIOD_DAYS = [7, 14, 28];

/** "17/10 → 31/10" — the history window, written with dates only. */
function periodLabel(asOf, days) {
  const ddmm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
  return `${ddmm(addDays(asOf, -days))} → ${ddmm(asOf)}`;
}

export default function Filters({ value, onChange, banks, categories, asOf, showBank, defaults }) {
  const set = (key) => (v) => onChange({ ...value, [key]: v });

  return (
    <Group gap="sm" align="flex-end" wrap="wrap">
      {showBank && (
        <Select
          label={fr.filters.bank}
          w={200}
          allowDeselect={false}
          value={value.bank_id}
          onChange={set("bank_id")}
          data={[
            { value: "ALL", label: fr.filters.all },
            ...banks.map((b) => ({ value: b.bank_id, label: `${b.bank_id} · ${b.name ?? ""}`.replace(/ · $/, "") })),
          ]}
        />
      )}
      <Select
        label={fr.filters.channel}
        w={170}
        allowDeselect={false}
        value={value.channel}
        onChange={set("channel")}
        data={CHANNELS.map((c) => ({ value: c, label: label("channelsShort", c) }))}
      />
      {asOf && (
        <Select
          label={fr.filters.period}
          w={170}
          allowDeselect={false}
          value={String(value.days)}
          onChange={(v) => onChange({ ...value, days: Number(v) })}
          data={PERIOD_DAYS.map((d) => ({ value: String(d), label: periodLabel(asOf, d) }))}
        />
      )}
      <Select
        label={fr.filters.category}
        w={240}
        clearable
        placeholder={fr.filters.all}
        value={value.category}
        onChange={set("category")}
        data={categories.map((c) => ({ value: c.code, label: c.label_fr }))}
      />
      <Button variant="subtle" onClick={() => onChange(defaults)}>
        {fr.filters.reset}
      </Button>
    </Group>
  );
}
