// theme.js — the visual identity, in one place. SATIM-inspired: deep red + white on a light grey background.
// Red is kept for what matters (active menu, forecast, peaks, high alerts); green = normal, orange = warning.
// No official logo is used: the brand mark in the header is a plain "TF" monogram.
import { createTheme } from "@mantine/core";

// 10 shades, index 6 = the brand red.
const satim = ["#fdedef", "#f8d5d9", "#f0aab2", "#e77b87", "#df5262", "#d9374a", "#c8102e", "#ac0d27", "#910a21", "#75071a"];

export const brand = {
  red: satim[6],
  ink: "#1f2329", // main text, observed volumes
  muted: "#6b7280",
  line: "#e5e7eb",
  page: "#f5f6f8",
  band: "rgba(200, 16, 46, 0.12)", // 80 % uncertainty band
  forecastZone: "rgba(200, 16, 46, 0.035)",
};

export const theme = createTheme({
  primaryColor: "satim",
  primaryShade: 6,
  colors: { satim },
  fontFamily: "Inter, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
  headings: {
    fontWeight: "650",
    sizes: { h1: { fontSize: "1.6rem" }, h2: { fontSize: "1.3rem" }, h3: { fontSize: "1.1rem" }, h4: { fontSize: "1rem" } },
  },
  defaultRadius: "sm",
  components: {
    Card: { defaultProps: { withBorder: true, radius: "sm", padding: "md", shadow: "none" } },
    Badge: { defaultProps: { radius: "sm" } },
    Button: { defaultProps: { radius: "sm" } },
  },
});
