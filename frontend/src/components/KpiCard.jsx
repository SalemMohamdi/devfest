// KpiCard — one key figure: label + icon, big value, one line of comparison, optional link.
// `accent` = brand-red top border, used for the card that matters most (the next expected peak).
import { Card, Group, Skeleton, Stack, Text, ThemeIcon } from "@mantine/core";
import Icon from "./Icon.jsx";

export default function KpiCard({ label, icon, color = "gray", value, unit, children, accent = false, loading = false, footer }) {
  return (
    <Card className={accent ? "tf-kpi-accent" : undefined} h="100%">
      <Stack gap={6} h="100%">
        <Group justify="space-between" wrap="nowrap" gap="xs">
          <Text size="xs" c="dimmed" fw={600} tt="uppercase" style={{ letterSpacing: 0.3 }}>
            {label}
          </Text>
          <ThemeIcon variant="light" color={color} size="md">
            <Icon name={icon} size={16} />
          </ThemeIcon>
        </Group>
        {loading ? (
          <Skeleton h={30} w="70%" />
        ) : (
          <Group gap={6} align="baseline" wrap="nowrap">
            <Text fz={typeof value === "string" && value.length > 18 ? 17 : 26} fw={700} lh={1.15} className="tf-num">
              {value}
            </Text>
            {unit && (
              <Text size="sm" c="dimmed">
                {unit}
              </Text>
            )}
          </Group>
        )}
        <div style={{ flex: 1 }}>{!loading && children}</div>
        {footer}
      </Stack>
    </Card>
  );
}
