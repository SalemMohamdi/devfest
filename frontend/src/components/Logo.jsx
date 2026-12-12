// PeakCast logo (chosen by the team, drawn in docs/brand/tech_wordmarks.html).
//   - PeakCastLogo: the wordmark "PE^KCAST" where the A is a red forecast curve rising to a peak.
//   - PeakMark: the peak alone, for small places (mobile drawer, browser tab = public/favicon.svg).
// Letters use currentColor, so the same logo works on white (charcoal text) and on dark/red backgrounds (white text).
// textLength fixes each word's width, so the peak stays aligned whatever font the computer has.
const RED = "#c8102e";

export function PeakCastLogo({ height = 28, color = "var(--tf-ink)", peak = RED, title = "PeakCast" }) {
  return (
    <svg viewBox="0 0 540 160" height={height} width={(height * 540) / 160} role="img" aria-label={title}
         style={{ color, display: "block", flex: "none" }}>
      <text x="8" y="124" fontSize="112" fontWeight="850" letterSpacing="-2" fill="currentColor"
            textLength="128" lengthAdjust="spacingAndGlyphs">PE</text>
      <path d="M144 124C160 124 170 46 188 30C206 46 216 124 232 124" fill="none" stroke={peak} strokeWidth="22"
            strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="188" cy="22" r="12" fill={peak} />
      <text x="244" y="124" fontSize="112" fontWeight="850" fill="currentColor"
            textLength="68" lengthAdjust="spacingAndGlyphs">K</text>
      <text x="322" y="124" fontSize="112" fontWeight="300" fill="currentColor"
            textLength="208" lengthAdjust="spacingAndGlyphs">CAST</text>
    </svg>
  );
}

export function PeakMark({ size = 28, peak = RED }) {
  return (
    <svg viewBox="0 0 120 120" width={size} height={size} aria-hidden="true" style={{ display: "block", flex: "none" }}>
      <path d="M14 104C34 104 44 30 60 22C76 30 86 104 106 104" fill="none" stroke={peak} strokeWidth="18"
            strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="60" cy="14" r="11" fill={peak} />
    </svg>
  );
}
