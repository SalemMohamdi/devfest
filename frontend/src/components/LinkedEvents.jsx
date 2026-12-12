import { Anchor, Stack, Text } from "@mantine/core";
import { Link } from "react-router-dom";
import { fmtPeriod, fr } from "../i18n/fr.js";
import { calendarEventPath } from "../routes.js";
import { linkedIds } from "../utils/ops.js";

export default function LinkedEvents({ alert, eventsById = {}, compact = false }) {
  const ids = linkedIds(alert);
  if (!ids.length) return null;

  return (
    <Stack gap={4}>
      {!compact && <Text size="xs" c="dimmed">{fr.alert.linkedEvents}</Text>}
      {ids.map((id) => {
        const event = eventsById[id];
        return (
          <Anchor key={id} component={Link} to={calendarEventPath(id, alert.alert_id)}
                  size={compact ? "xs" : "sm"} fw={500} underline="always" className="tf-linked-event">
            {event?.title ?? fr.alert.viewEvent}
            {event && (
              <Text span size="xs" c="dimmed" fw={400}>
                {compact ? " · " : <br />}{fmtPeriod(event.start, event.end)}
              </Text>
            )}
          </Anchor>
        );
      })}
    </Stack>
  );
}
