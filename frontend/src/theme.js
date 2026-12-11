// theme.js — the design tokens, in ONE place. Colors, gradients, radius, shadows, spacing, motion and type all live here.
//   - Mantine reads `theme` (components, primary color, fonts).
//   - Plain CSS reads the same values as `--tf-*` variables, injected by `cssVariablesResolver` (see styles.css).
//   - Charts (Recharts) read `brand` directly.
// Identity: deep red + white on a light grey page. No official logo is used: the brand mark is a plain "TF" monogram.
// Color meanings (keep them separate, so red always means "look here"):
//   brand red = navigation, main buttons · peak red = expected volume peaks and urgent alerts
//   forecast blue = the forecast line and its 80 % band · ink = observed volumes · grey dashed = usual level
import { createTheme } from "@mantine/core";

// 10 shades, index 6 = the brand red.
const satim = ["#fdedef", "#f8d5d9", "#f0aab2", "#e77b87", "#df5262", "#d9374a", "#c8102e", "#ac0d27", "#910a21", "#75071a"];
// Same red family, one step darker (index 6 = satim[8]): "haute" alerts, so high and medium stay distinct.
const satimDeep = ["#fbe9ec", "#f3cdd3", "#e39aa6", "#d06478", "#bd3a52", "#a8213b", "#910a21", "#7c081c", "#660617", "#4f0411"];

export const brand = {
  red: satim[6],
  redDeep: satim[8],
  ink: "#1f2329", // main text, observed volumes
  muted: "#5c636e", // secondary text: 6.1:1 on white, 5.6:1 on the page grey (WCAG AA needs 4.5:1)
  line: "#e5e7eb",
  page: "#f5f6f8",
  surface: "#ffffff",
  forecast: "#1c5fb8", // forecast line
  band: "rgba(28, 95, 184, 0.14)", // 80 % uncertainty band
  forecastZone: "rgba(28, 95, 184, 0.04)",
  peak: satim[6], // expected volume peak markers
  wallBg: "#14171c",
  wallSurface: "#1d2128",
  wallText: "#f3f4f6",
  wallMuted: "#a3a9b3", // 7:1 on the wall surface
  wallLine: "#2c313a",
};

// Gradients: only three, each with one job. White text on gradBrand stays above 6:1 at both ends.
export const gradients = {
  brand: `linear-gradient(135deg, ${satim[7]} 0%, ${satim[9]} 100%)`, // login panel, active menu item
  brandSoft: `linear-gradient(180deg, ${satim[0]} 0%, rgba(253, 237, 239, 0) 100%)`, // top of the key KPI card
  wall: `linear-gradient(180deg, #1d2128 0%, ${brand.wallBg} 100%)`, // wall screen background
};

export const tokens = {
  radius: { sm: "6px", md: "10px", lg: "14px", pill: "999px" },
  shadow: {
    card: "0 1px 2px rgba(16, 24, 40, 0.05)",
    raised: "0 6px 16px -4px rgba(16, 24, 40, 0.10), 0 2px 4px rgba(16, 24, 40, 0.05)",
    glow: `0 4px 14px -4px rgba(172, 13, 39, 0.55)`,
  },
  space: { xs: "4px", sm: "8px", md: "16px", lg: "24px", xl: "32px" },
  motion: { fast: "150ms", base: "240ms", slow: "520ms", ease: "cubic-bezier(0.2, 0.7, 0.2, 1)" },
  sidebar: { expanded: 248, collapsed: 72 },
};

// System fonts only: identical metrics on every demo laptop and nothing to download.
const FONT = "'Segoe UI Variable', 'Segoe UI', system-ui, -apple-system, Roboto, 'Helvetica Neue', Arial, sans-serif";

export const theme = createTheme({
  primaryColor: "satim",
  primaryShade: 6,
  colors: { satim, satimDeep },
  fontFamily: FONT,
  headings: {
    fontFamily: FONT,
    fontWeight: "650",
    sizes: { h1: { fontSize: "1.6rem" }, h2: { fontSize: "1.35rem" }, h3: { fontSize: "1.1rem" }, h4: { fontSize: "1rem" } },
  },
  defaultRadius: "md",
  radius: { xs: "4px", sm: tokens.radius.sm, md: tokens.radius.md, lg: tokens.radius.lg, xl: "20px" },
  focusRing: "auto",
  components: {
    Card: { defaultProps: { withBorder: true, radius: "md", padding: "md", shadow: "none" } },
    Badge: { defaultProps: { radius: "sm" } },
    Button: { defaultProps: { radius: "md" } },
  },
});

/** Turns the tokens above into CSS variables (--tf-*), so styles.css never repeats a raw value. */
export const cssVariablesResolver = () => ({
  variables: {
    "--tf-brand": brand.red,
    "--tf-brand-deep": brand.redDeep,
    "--tf-ink": brand.ink,
    "--tf-muted": brand.muted,
    "--tf-line": brand.line,
    "--tf-page": brand.page,
    "--tf-surface": brand.surface,
    "--tf-forecast": brand.forecast,
    "--tf-peak": brand.peak,
    "--tf-danger": brand.red,
    "--tf-wall-bg": brand.wallBg,
    "--tf-wall-surface": brand.wallSurface,
    "--tf-wall-text": brand.wallText,
    "--tf-wall-line": brand.wallLine,
    "--tf-grad-brand": gradients.brand,
    "--tf-grad-brand-soft": gradients.brandSoft,
    "--tf-grad-wall": gradients.wall,
    "--tf-radius-sm": tokens.radius.sm,
    "--tf-radius-md": tokens.radius.md,
    "--tf-radius-lg": tokens.radius.lg,
    "--tf-radius-pill": tokens.radius.pill,
    "--tf-shadow-card": tokens.shadow.card,
    "--tf-shadow-raised": tokens.shadow.raised,
    "--tf-shadow-glow": tokens.shadow.glow,
    "--tf-motion-fast": tokens.motion.fast,
    "--tf-motion-base": tokens.motion.base,
    "--tf-motion-slow": tokens.motion.slow,
    "--tf-ease": tokens.motion.ease,
    "--tf-sidebar-expanded": `${tokens.sidebar.expanded}px`,
    "--tf-sidebar-collapsed": `${tokens.sidebar.collapsed}px`,
  },
  // Mantine's own "dimmed" grey is about 3.3:1 on white: too faint for small text. Use the AA-compliant muted grey.
  light: { "--mantine-color-dimmed": brand.muted, "--mantine-color-body": brand.page },
  // Wall screen only (forced dark): cards on a slightly lighter surface, secondary text at about 7:1.
  dark: { "--mantine-color-dimmed": brand.wallMuted, "--mantine-color-body": brand.wallSurface },
});
