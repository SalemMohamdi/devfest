// FilterBar — the same filter toolbar on every page (alerts, audit, calendar, dashboard, forecasts).
//   header : icon + title ("Filtres" or "Périmètre") + number of active filters · result count · reset · page actions
//   fields : a responsive grid; every field has the same height, label style and "active" look
// Field helpers keep the pages short: <FilterSelect>, <FilterText>, <FilterField> (any other control, e.g. SegmentedControl).
// A field with a value gets a brand-tinted border, so active filters are visible at a glance.
import { Badge, Button, Group, Input, Select, Text, TextInput } from "@mantine/core";
import { fr } from "../i18n/fr.js";
import Icon from "./Icon.jsx";

const LABEL = { label: "tf-filter-label" };
// className goes on the field's root element (Mantine passes other attributes to the inner <input>).
const fieldClass = (on) => (on ? "tf-filter-field tf-filter-on" : "tf-filter-field");

export default function FilterBar({ title = fr.filters.title, icon = "filter", active = 0, onReset, summary, actions, children }) {
  return (
    <section className="tf-filterbar" aria-label={title}>
      <div className="tf-filterbar-head">
        <Group gap={8} wrap="nowrap">
          <span className="tf-filterbar-icon" aria-hidden="true">
            <Icon name={icon} size={15} />
          </span>
          <Text fw={650} size="sm">
            {title}
          </Text>
          {active > 0 && (
            <Badge size="sm" variant="filled" color="satim" circle aria-label={fr.filters.activeHint(active)}>
              {active}
            </Badge>
          )}
        </Group>
        <Group gap="sm" wrap="wrap" justify="flex-end">
          {summary && (
            <Text size="sm" c="dimmed" className="tf-num">
              {summary}
            </Text>
          )}
          {onReset && (
            <Button size="xs" variant="subtle" color="gray" disabled={!active} onClick={onReset}
                    leftSection={<Icon name="reset" size={14} />}>
              {fr.filters.reset}
            </Button>
          )}
          {actions}
        </Group>
      </div>
      <div className="tf-filterbar-fields">{children}</div>
    </section>
  );
}

/** Select with the shared look. Clearable by default ("Tous" when empty). */
export function FilterSelect({ value, clearable = true, ...props }) {
  return (
    <Select size="sm" classNames={LABEL} placeholder={fr.filters.all} clearable={clearable} value={value}
            comboboxProps={{ shadow: "md" }} className={fieldClass(clearable && value)} {...props} />
  );
}

/** Text or date input with the shared look; text inputs get a search icon. */
export function FilterText({ value, type = "text", ...props }) {
  return (
    <TextInput size="sm" classNames={LABEL} type={type} value={value} className={fieldClass(value)}
               leftSection={type === "text" ? <Icon name="search" size={15} /> : undefined} {...props} />
  );
}

/** Any other control (SegmentedControl, Switch…) with the same label style. */
export function FilterField({ label, children, wide = false }) {
  return (
    <Input.Wrapper label={label} classNames={LABEL} className="tf-filter-field" data-wide={wide || undefined}>
      <div>{children}</div>
    </Input.Wrapper>
  );
}

/** Count the filters that have a value (for the badge and the reset button). */
export const countActive = (filters) => Object.values(filters).filter((v) => v != null && v !== "").length;
