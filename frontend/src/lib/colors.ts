/**
 * The "Atlas" colour scheme - the ONLY place where colour values are defined.
 * The Mantine theme and the CSS variables are derived from this object; no other file holds a hex value.
 */
export const colors = {
  surface: "#ffffff",
  page: "#f5f6f4",
  text: "#16232e",
  textSecondary: "#52606d",
  border: "#d7dce1",
  grid: "#e6e9ec",
  axis: "#b4bcc4",
  /** Interface colour (teal), ten shades; shade 7 is the primary one. */
  atlas: ["#ecfafa", "#d1f3f2", "#a9e4e4", "#4bc6c6", "#1ba6a7", "#009a9a", "#128585", "#0a6565", "#034747", "#003030"],
  accent: { bg: "#fff4ee", bgStrong: "#ffe5d7", light: "#e7792f", mid: "#d8670e", dark: "#8f4100" },
  /** Categorical series in a fixed order: the colour follows the object, not its rank. */
  series: ["#009a9a", "#aa295f", "#1f5dc2", "#d8670e", "#9d6fe3"],
  /** Sequential map scale, five classes, low to high. */
  sequential: ["#4bc6c6", "#1ba6a7", "#128585", "#0a6565", "#034747"],
  /** Diverging scale: strong decrease, decrease, no change, increase, strong increase. */
  diverging: ["#8f4100", "#e7792f", "#e3e6e9", "#1ba6a7", "#0a6565"],
  zeroHatch: "#8792a0",
  noData: "#cfd4da",
  selected: "#16232e",
  gapBand: "#eef0f2",
  fillBand: "#fff4ee",
  status: { ok: "#1b7a45", warn: "#8a5a00", error: "#b3261e", off: "#52606d" },
} as const;

export const PRIMARY = colors.atlas[7];

/** Text colour that is readable on a class colour (two lightest classes take dark text). */
export function textOn(fill: string): string {
  const light: string[] = [
    colors.sequential[0],
    colors.sequential[1],
    colors.diverging[1],
    colors.diverging[2],
    colors.diverging[3],
  ];
  return light.includes(fill) || fill === colors.surface || fill === colors.noData ? colors.text : colors.surface;
}

export function seriesColor(index: number): string {
  return colors.series[index % colors.series.length];
}

/** CSS custom properties, set once on <html> so stylesheets never repeat a colour value. */
export function cssVariables(): Record<string, string> {
  return {
    "--sa-surface": colors.surface,
    "--sa-page": colors.page,
    "--sa-text": colors.text,
    "--sa-text-secondary": colors.textSecondary,
    "--sa-border": colors.border,
    "--sa-grid": colors.grid,
    "--sa-primary": PRIMARY,
    "--sa-primary-hover": colors.atlas[8],
    "--sa-primary-bg": colors.atlas[0],
    "--sa-primary-bg-strong": colors.atlas[1],
    "--sa-accent-bg": colors.accent.bg,
    "--sa-nodata": colors.noData,
    "--sa-hatch": colors.zeroHatch,
    "--sa-selected": colors.selected,
    "--sa-ok": colors.status.ok,
    "--sa-warn": colors.status.warn,
    "--sa-error": colors.status.error,
    "--sa-off": colors.status.off,
  };
}
