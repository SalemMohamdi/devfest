// ErrorBoundary — if one page fails while rendering, show a French message instead of a blank app.
// The sidebar and header stay usable. `resetKey` (the current path) clears the error after navigation.
import { Component } from "react";
import { Button, Card, Group, Stack, Text, Title } from "@mantine/core";
import { Link } from "react-router-dom";
import { fr } from "../i18n/fr.js";
import Icon from "./Icon.jsx";

export default class ErrorBoundary extends Component {
  state = { error: null };

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error("[ui] page render error", error, info?.componentStack);
  }

  componentDidUpdate(prev) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <Card maw={560} mx="auto" mt="xl" role="alert">
        <Stack gap="sm" align="flex-start">
          <Icon name="info" size={28} color="var(--tf-danger)" />
          <Title order={3}>{fr.errors.pageErrorTitle}</Title>
          <Text c="dimmed">{fr.errors.pageErrorText}</Text>
          <Group gap="sm">
            <Button onClick={() => this.setState({ error: null })}>{fr.errors.pageErrorRetry}</Button>
            <Button component={Link} to="/" variant="default">
              {fr.errors.pageErrorHome}
            </Button>
          </Group>
        </Stack>
      </Card>
    );
  }
}
