// Temporary page for menu entries whose page is not built yet (FE-3..FE-8, DO-7). Shows only the page title.
import { Title } from "@mantine/core";
import { fr } from "../i18n/fr.js";

export default function Placeholder({ navKey }) {
  return <Title order={2}>{fr.nav[navKey]}</Title>;
}
