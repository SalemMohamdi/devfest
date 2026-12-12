// AssistantWidget — the assistant's round button, bottom right of every page, and the chat panel it opens.
// The panel is not modal: the page behind stays usable. "Agrandir" opens the same conversation on /assistant.
import { useEffect } from "react";
import { ActionIcon, Group, Paper, Text, Tooltip } from "@mantine/core";
import { Link } from "react-router-dom";
import { fr } from "../i18n/fr.js";
import { ASSISTANT_PATH } from "../routes.js";
import AssistantChat from "./AssistantChat.jsx";
import Icon from "./Icon.jsx";

const t = fr.assistant;

export default function AssistantWidget({ assistant, opened, onToggle, onClose, onFollowLink }) {
  useEffect(() => {
    if (!opened) return undefined;
    const onKey = (event) => event.key === "Escape" && !event.defaultPrevented && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [opened, onClose]);

  return (
    <>
      {opened && (
        <Paper withBorder radius="lg" shadow="xl" className="tf-assistant-panel" role="dialog" aria-label={fr.nav.assistant}>
          <Group justify="space-between" wrap="nowrap" px="md" py="xs" className="tf-assistant-panel-head">
            <Group gap={8} wrap="nowrap">
              <Icon name="sparkles" size={18} />
              <Text fw={650}>{fr.nav.assistant}</Text>
            </Group>
            <Group gap={4} wrap="nowrap">
              {assistant.turns.length > 0 && (
                <Tooltip label={t.reset} withArrow>
                  <ActionIcon variant="transparent" color="white" disabled={assistant.busy} onClick={assistant.reset} aria-label={t.reset}>
                    <Icon name="reset" size={17} />
                  </ActionIcon>
                </Tooltip>
              )}
              <Tooltip label={t.expand} withArrow>
                <ActionIcon variant="transparent" color="white" component={Link} to={ASSISTANT_PATH} onClick={onClose} aria-label={t.expand}>
                  <Icon name="external" size={17} />
                </ActionIcon>
              </Tooltip>
              <ActionIcon variant="transparent" color="white" onClick={onClose} aria-label={fr.common.close}>
                <Icon name="close" size={18} />
              </ActionIcon>
            </Group>
          </Group>
          {/* Links inside answers open a page behind the panel */}
          <div className="tf-assistant-panel-body" onClick={(event) => event.target.closest("a") && onFollowLink()}>
            <AssistantChat assistant={assistant} compact />
          </div>
        </Paper>
      )}
      <Tooltip label={t.open} position="left" withArrow disabled={opened}>
        <ActionIcon size={56} radius="50%" variant="filled" color="satim" className="tf-assistant-fab" onClick={onToggle}
                    aria-expanded={opened} aria-label={opened ? t.hide : t.open}>
          <Icon name={opened ? "close" : "sparkles"} size={26} />
        </ActionIcon>
      </Tooltip>
    </>
  );
}
