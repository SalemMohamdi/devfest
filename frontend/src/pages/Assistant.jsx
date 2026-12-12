// Assistant page — the full-width view of the conversation opened from the floating button (AssistantWidget).
import { Button, Stack } from "@mantine/core";
import { useOutletContext } from "react-router-dom";
import AssistantChat from "../components/AssistantChat.jsx";
import Icon from "../components/Icon.jsx";
import PageHeader from "../components/PageHeader.jsx";
import { fr } from "../i18n/fr.js";

export default function Assistant() {
  const { assistant } = useOutletContext(); // shared with the floating panel (Layout)
  return (
    <Stack gap="md" maw={1100} mx="auto">
      <PageHeader title={fr.nav.assistant} subtitle={fr.assistant.subtitle}>
        {assistant.turns.length > 0 && (
          <Button variant="default" size="sm" disabled={assistant.busy} leftSection={<Icon name="reset" size={16} />}
                  onClick={assistant.reset}>
            {fr.assistant.reset}
          </Button>
        )}
      </PageHeader>
      <AssistantChat assistant={assistant} />
    </Stack>
  );
}
