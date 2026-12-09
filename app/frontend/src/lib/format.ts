// Number and text formatting (spec §8.3).
export const NBSP = ' ';
export const MINUS = '−';
export const UP_TEXT = '#0f766e';
export const DOWN_TEXT = '#c2410c';
export const MUTED = '#5b6270';

/** 4487 -> "4 487" (non-breaking space). */
export function fmt(n: number): string {
  return String(Math.abs(Math.round(n))).replace(/\B(?=(\d{3})+(?!\d))/g, NBSP);
}

/** Signed change: "+144", "−3" (U+2212), "0". */
export function sgn(n: number): string {
  return n > 0 ? '+' + fmt(n) : n < 0 ? MINUS + fmt(n) : '0';
}

/** Text colour of a change value. */
export function dcol(n: number): string {
  return n > 0 ? UP_TEXT : n < 0 ? DOWN_TEXT : MUTED;
}

/** One decimal with a comma, e.g. 14.94 -> "14,9". */
export function dec1(x: number): string {
  return (Math.round(x * 10) / 10).toFixed(1).replace('.', ',');
}

/** Change in percent: only when b >= 10; "+6,0%", "−6,5%", "0,0%". Empty string when not shown. */
export function pct(b: number, v: number): string {
  if (b < 10) return '';
  const p = ((v - b) / b) * 100;
  const s = dec1(Math.abs(p));
  if (s === '0,0') return '0,0%';
  return (p > 0 ? '+' : MINUS) + s + '%';
}

/** Share with one decimal: 0.149 -> "14,9%". */
export function share1(x: number): string {
  return dec1(x * 100) + '%';
}

export function plural(n: number, one: string, many: string): string {
  return n === 1 ? one : many;
}

export function clubsWord(n: number): string {
  return plural(n, 'клуб', 'клуба');
}

const MON = ['яну', 'фев', 'мар', 'апр', 'май', 'юни', 'юли', 'авг', 'сеп', 'окт', 'ное', 'дек'];

/** Version label for display: "2026-09-25" -> "25.09.2026", "2022-04" -> "04.2022". */
export function vlab(label: string): string {
  return label.length === 7 ? label.slice(5) + '.' + label.slice(0, 4) : label.slice(8) + '.' + label.slice(5, 7) + '.' + label.slice(0, 4);
}

/** Chip label in the version panel: "25 сеп" (day) or "апр" (month). */
export function chipLabel(label: string): string {
  return label.length === 7 ? MON[+label.slice(5) - 1] : +label.slice(8) + ' ' + MON[+label.slice(5, 7) - 1];
}

/** UTC ISO timestamp -> "DD.MM.YYYY" in Europe/Sofia. */
export function sofiaDate(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const parts = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Sofia', day: '2-digit', month: '2-digit', year: 'numeric' }).formatToParts(d);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? '';
  return `${get('day')}.${get('month')}.${get('year')}`;
}

/** ISO date "2019-12-03" -> "12.2019". */
export function monthYear(iso: string | null | undefined): string {
  if (!iso) return '';
  return iso.slice(5, 7) + '.' + iso.slice(0, 4);
}

export function capitalize(s: string): string {
  return s ? s.charAt(0).toLocaleUpperCase('bg') + s.slice(1) : s;
}

export function lowerBg(s: string): string {
  return s.toLocaleLowerCase('bg');
}

/** Added count with a plus sign; zero is "0", never "+0" (spec A.1, FIX_SPEC_1 C2). */
export function plusCount(n: number): string {
  return n ? '+' + fmt(n) : '0';
}

/** Removed count with U+2212; zero is "0", never "−0". */
export function minusCount(n: number): string {
  return n ? MINUS + fmt(n) : '0';
}
