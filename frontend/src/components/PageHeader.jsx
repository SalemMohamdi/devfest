// PageHeader — the same title block on every page: title, one line of context, actions on the right.
import { Group, Text, Title } from "@mantine/core";

export default function PageHeader({ title, subtitle, children }) {
  return (
    <Group justify="space-between" align="flex-end" wrap="wrap" gap="sm" mb={4}>
      <div style={{ minWidth: 0 }}>
        <Title order={2}>{title}</Title>
        {subtitle && (
          <Text size="sm" c="dimmed" mt={2}>
            {subtitle}
          </Text>
        )}
      </div>
      {children && (
        <Group gap="sm" align="flex-end" wrap="wrap">
          {children}
        </Group>
      )}
    </Group>
  );
}
