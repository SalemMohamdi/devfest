// AlertItem — one alert as a compact row for the dashboard, wall, and notification preview.
import { Anchor, Badge, Group, Stack, Text } from "@mantine/core";
import { Link } from "react-router-dom";
import { colors, fmtPeriod, fr, label } from "../i18n/fr.js";
import { alertPath } from "../routes.js";
import { alertReason } from "../utils/ops.js";

export default function AlertItem({ alert: a, showBank = false, link = true }) {
  return (
    <Group gap="sm" wrap="nowrap" align="flex-start" py={8} className="tf-row"
           style={{ borderBottom: "1px solid var(--mantine-color-gray-2)" }}>
      <div style={{ width: 4, alignSelf: "stretch", borderRadius: 2,
                    background: `var(--mantine-color-${colors.priority[a.priority]}-6)` }} />
      <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
        <Group justify="space-between" wrap="nowrap" gap="xs">
          <Text size="sm" fw={600}>
            {fr.alert.title}
          </Text>
          <Group gap={4} wrap="nowrap">
            <Badge size="xs" color={colors.priority[a.priority]}>
              {fr.alert.priority[a.priority]}
            </Badge>
            <Badge size="xs" variant="light" color="gray">
              {label("horizons", a.horizon)}
            </Badge>
          </Group>
        </Group>
        <Text size="xs" c="dimmed">
          {showBank ? `${a.bank_id} · ` : ""}
          {a.channel ? label("channelsShort", a.channel) : fr.alert.bankTotal} · {fmtPeriod(a.start, a.end)}
        </Text>
        <Text size="xs" lineClamp={2}>
          {alertReason(a)}
        </Text>
        {link && (
          <Anchor component={Link} to={alertPath(a.alert_id)} size="xs">
            {fr.common.details}
          </Anchor>
        )}
      </Stack>
    </Group>
  );
}
