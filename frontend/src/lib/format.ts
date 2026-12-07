/** Formatting for display only (bg-BG). The API always carries raw numbers. */
const INT = new Intl.NumberFormat("bg-BG", { maximumFractionDigits: 0 });
const PCT = new Intl.NumberFormat("bg-BG", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const DATE_TIME = new Intl.DateTimeFormat("bg-BG", {
  timeZone: "Europe/Sofia",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export const DASH = "–";

export function fmtInt(value: number | null | undefined): string {
  return value === null || value === undefined ? DASH : INT.format(value);
}

/** Percent with one decimal, rounded only here. */
export function fmtPct(value: number | null | undefined): string {
  return value === null || value === undefined ? DASH : `${PCT.format(value)}%`;
}

/** Signed integer: the direction is carried by the sign, never by colour alone. */
export function fmtSigned(value: number | null | undefined): string {
  if (value === null || value === undefined) return DASH;
  if (value === 0) return "0";
  return `${value > 0 ? "+" : "−"}${INT.format(Math.abs(value))}`;
}

export function fmtSignedPct(value: number | null | undefined): string {
  if (value === null || value === undefined) return DASH;
  if (value === 0) return `${PCT.format(0)}%`;
  return `${value > 0 ? "+" : "−"}${PCT.format(Math.abs(value))}%`;
}

/** A version label as shown to people: day precision DD.MM.YYYY, month precision MM.YYYY (never an invented day). */
export function fmtLabel(label: string | null | undefined): string {
  if (!label) return DASH;
  const parts = label.split("-");
  if (parts.length === 3) return `${parts[2]}.${parts[1]}.${parts[0]}`;
  if (parts.length === 2) return `${parts[1]}.${parts[0]}`;
  return label;
}

/** A period of an event series: "2024" or "2024-03" -> "03.2024". */
export function fmtPeriod(period: string): string {
  return fmtLabel(period);
}

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return DASH;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? DASH : DATE_TIME.format(d);
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return DASH;
  return fmtLabel(iso.slice(0, 10));
}

/** Arrow + sign + text for a change; used wherever growth or decline is shown. */
export function trend(delta: number | null | undefined): { symbol: string; word: string } {
  if (delta === null || delta === undefined) return { symbol: "", word: "няма данни" };
  if (delta > 0) return { symbol: "▲", word: "увеличение" };
  if (delta < 0) return { symbol: "▼", word: "намаление" };
  return { symbol: "＝", word: "без промяна" };
}

export function compareByValueThenCode<T extends { code?: string; id?: string | null }>(
  value: (row: T) => number,
): (a: T, b: T) => number {
  return (a, b) => value(b) - value(a) || String(a.code ?? a.id ?? "").localeCompare(String(b.code ?? b.id ?? ""));
}
