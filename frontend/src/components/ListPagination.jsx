// ListPagination — "13–24 sur 57" + page buttons, under any paged list (alerts, audit).
// Hidden when everything fits on one page. `page` is 1-based.
import { Group, Pagination, Text } from "@mantine/core";
import { fr } from "../i18n/fr.js";

export default function ListPagination({ total, page, pageSize, onChange }) {
  const pages = Math.ceil(total / pageSize);
  if (pages <= 1) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, total);
  return (
    <Group justify="space-between" wrap="wrap" gap="sm" className="tf-pagination">
      <Text size="sm" c="dimmed" className="tf-num">
        {fr.pagination.range(from, to, total)}
      </Text>
      <Pagination total={pages} value={page} onChange={onChange} size="sm" radius="md" withEdges={pages > 5}
                  getControlProps={(control) => ({ "aria-label": fr.pagination.controls[control] })} />
    </Group>
  );
}
