// Icon — a small set of line icons drawn here (no icon package added: CLAUDE.md §2).
// Usage: <Icon name="bell" size={18} />. Unknown names draw nothing.
const PATHS = {
  dashboard: "M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z",
  chart: "M4 19h16M6 16l4-5 3 3 5-7",
  calendar: "M5 6h14v14H5zM5 10h14M9 3v4M15 3v4",
  plus: "M12 5v14M5 12h14",
  check: "M5 12l4 4 10-10",
  sparkles: "M12 3l1.8 4.7 4.7 1.8-4.7 1.8L12 16l-1.8-4.7-4.7-1.8 4.7-1.8zM19 15l.8 2.2 2.2.8-2.2.8L19 21l-.8-2.2-2.2-.8 2.2-.8z",
  bell: "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0",
  shield: "M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z",
  list: "M9 6h11M9 12h11M9 18h11M4 6h1M4 12h1M4 18h1",
  settings: "M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6zM12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1",
  bank: "M3 10l9-6 9 6M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18",
  gauge: "M4 18a8 8 0 1 1 16 0M12 18l4-6",
  monitor: "M3 5h18v11H3zM8 20h8M12 16v4",
  peak: "M3 19l6-8 4 4 4-9 4 13",
  activity: "M3 12h4l3-7 4 14 3-7h4",
  logout: "M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10",
  arrowUp: "M12 19V5M6 11l6-6 6 6",
  arrowDown: "M12 5v14M6 13l6 6 6-6",
  clock: "M12 7v5l3 2M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18",
  info: "M12 11v6M12 7v.5M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18",
  external: "M14 4h6v6M20 4l-9 9M18 14v6H4V6h6",
  chevronLeft: "M15 6l-6 6 6 6",
  filter: "M4 5h16l-6 7.5V18l-4 2v-7.5z",
  search: "M11 4a7 7 0 1 0 0 14a7 7 0 1 0 0-14zM20 20l-4-4",
  reset: "M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4",
  chevronRight: "M9 6l6 6-6 6",
  close: "M6 6l12 12M18 6L6 18",
};

export default function Icon({ name, size = 18, stroke = 1.8, color = "currentColor", style }) {
  const d = PATHS[name];
  if (!d) return null;
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={stroke}
         strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={{ flexShrink: 0, ...style }}>
      <path d={d} />
    </svg>
  );
}
