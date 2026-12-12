// EmptyState — what a panel shows when there is nothing to list: an icon, one sentence, an optional next step.
// tone="ok" (green) when "nothing" is good news (no peak, no alert); default grey otherwise.
import { Button, Text } from "@mantine/core";
import { Link } from "react-router-dom";
import Icon from "./Icon.jsx";

export default function EmptyState({ icon = "info", text, tone, action }) {
  return (
    <div className="tf-empty" data-tone={tone}>
      <span className="tf-empty-icon" aria-hidden="true">
        <Icon name={icon} size={20} />
      </span>
      <Text size="sm" c="dimmed" maw={320}>
        {text}
      </Text>
      {action && (
        <Button component={Link} to={action.to} size="xs" variant="light" mt={4}>
          {action.label}
        </Button>
      )}
    </div>
  );
}
