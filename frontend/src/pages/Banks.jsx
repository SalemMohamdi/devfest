// Banks — the banks in the user's scope (GET /banks is already filtered by the server: a bank user sees only
// their bank). For each: name, nominal capacity, open channels with their launch date, open alerts.
import { useEffect, useState } from "react";
import { Alert, Badge, Card, Group, Loader, SimpleGrid, Stack, Table, Text } from "@mantine/core";
import { api } from "../api/client.js";
import PageHeader from "../components/PageHeader.jsx";
import { fmtDateTime, fr, label } from "../i18n/fr.js";
import { tx } from "../utils/ops.js";

export default function Banks() {
  const [banks, setBanks] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    Promise.all([api.getBanks(), api.getAlerts({ status: "nouvelle" })])
      .then(([b, a]) => {
        setBanks(b);
        setAlerts(a);
      })
      .catch((err) => setError(err.message));
  }, []);

  const P = fr.ui.banksPage;
  return (
    <Stack gap="md">
      <PageHeader title={fr.nav.banks} subtitle={P.subtitle} />
      {error && <Alert color="red">{error}</Alert>}
      {!banks && !error && <Loader />}
      <SimpleGrid cols={{ base: 1, md: 2, xl: 3 }} spacing="md">
        {(banks ?? []).map((b) => {
          const open = alerts.filter((a) => a.bank_id === b.bank_id).length;
          return (
            <Card key={b.bank_id}>
              <Group justify="space-between" wrap="nowrap" align="flex-start">
                <div>
                  <Text fw={700}>{b.name}</Text>
                  <Text size="xs" c="dimmed">
                    {b.bank_id}
                  </Text>
                </div>
                <Badge color={open ? "satim" : "green"} variant="light" style={{ flexShrink: 0 }}>
                  {fr.alert.count(open)}
                </Badge>
              </Group>
              <Text size="sm" mt="sm">
                {P.capacity} :{" "}
                <Text span fw={600} className="tf-num">
                  {tx(b.capacity_tx_per_hour)} {fr.forecast.txPerHour}
                </Text>
              </Text>
              <Text size="xs" c="dimmed" mt="sm" mb={4}>
                {P.channels}
              </Text>
              <Table verticalSpacing={3} fz="sm">
                <Table.Tbody>
                  {Object.entries(b.launches ?? {}).map(([ch, ts]) => (
                    <Table.Tr key={ch}>
                      <Table.Td>{label("channelsShort", ch)}</Table.Td>
                      <Table.Td ta="right" c="dimmed" className="tf-num">
                        {ts ? fmtDateTime(ts).slice(0, 10) : fr.common.none}
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Card>
          );
        })}
      </SimpleGrid>
    </Stack>
  );
}
