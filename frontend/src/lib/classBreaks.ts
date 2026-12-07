/**
 * Class breaks for the choropleth map. Five classes with "round" boundaries taken from the values;
 * zero and unknown are separate classes and never part of the scale.
 */
import { colors } from "./colors";
import { fmtInt } from "./format";

export interface MapClass {
  min: number;
  max: number;
  color: string;
  label: string;
}

export interface ClassScale {
  kind: "sequential" | "diverging";
  classes: MapClass[];
}

/** Largest "nice" number (1, 2, 5 x 10^n) that is not above the value. */
export function niceFloor(value: number): number {
  if (value <= 1) return 1;
  const pow = Math.pow(10, Math.floor(Math.log10(value)));
  const lead = value / pow;
  const step = lead >= 5 ? 5 : lead >= 2 ? 2 : 1;
  return step * pow;
}

/** Nearest "nice" number (1, 2, 3, 5 x 10^n). */
export function niceRound(value: number): number {
  if (value <= 1) return 1;
  const pow = Math.pow(10, Math.floor(Math.log10(value)));
  const lead = value / pow;
  let best = 1;
  for (const step of [1, 2, 3, 5, 10])
    if (Math.abs(Math.log(step / lead)) < Math.abs(Math.log(best / lead))) best = step;
  return best * pow;
}

const NICE_STEPS = [1, 2, 3, 5];

function nextNice(value: number): number {
  for (let pow = 1; pow < 1e12; pow *= 10) for (const step of NICE_STEPS) if (step * pow > value) return step * pow;
  return value + 1;
}

const range = (min: number, max: number): string => (min === max ? fmtInt(min) : `${fmtInt(min)}–${fmtInt(max)}`);

/**
 * Sequential scale over the positive values. Counts in the register are strongly skewed (one capital,
 * many small territories), so the class limits follow a geometric progression between the smallest and
 * the largest value and are then rounded to nice numbers. Compared maps pass the union of their values.
 */
export function sequentialScale(values: number[], k = 5): ClassScale {
  const positive = values.filter((v) => v > 0).sort((a, b) => a - b);
  if (positive.length === 0) return { kind: "sequential", classes: [] };
  const min = positive[0];
  const max = positive[positive.length - 1];
  const palette = colors.sequential;
  if (max <= k) {
    // few distinct small values: one class per integer
    const classes: MapClass[] = [];
    for (let v = 1; v <= max; v += 1) {
      classes.push({ min: v, max: v, color: palette[Math.min(palette.length - 1, v - 1)], label: fmtInt(v) });
    }
    return { kind: "sequential", classes };
  }
  const uppers: number[] = [];
  const ratio = max / Math.max(1, min);
  for (let i = 1; i < k; i += 1) {
    let upper = niceRound(Math.max(1, min) * Math.pow(ratio, i / k));
    const prev = uppers[uppers.length - 1] ?? 0;
    if (upper <= prev) upper = nextNice(prev);
    if (upper >= max) break;
    uppers.push(upper);
  }
  uppers.push(max);
  const classes: MapClass[] = [];
  let lower = 1;
  uppers.forEach((upper, i) => {
    // the darkest colours are kept for the highest classes even when fewer than five are needed
    const color = palette[palette.length - uppers.length + i];
    classes.push({ min: lower, max: upper, color, label: range(lower, upper) });
    lower = upper + 1;
  });
  return { kind: "sequential", classes };
}

/** Diverging scale with boundaries symmetric around zero; the middle class is exactly "no change". */
export function divergingScale(deltas: number[]): ClassScale {
  const maxAbs = deltas.reduce((m, v) => Math.max(m, Math.abs(v)), 0);
  const [strongDown, down, same, up, strongUp] = colors.diverging;
  if (maxAbs === 0) {
    return { kind: "diverging", classes: [{ min: 0, max: 0, color: same, label: "0" }] };
  }
  // the inner limit follows the typical size of a change (upper quartile of the non-zero ones), not the extreme
  const sizes = deltas
    .filter((v) => v !== 0)
    .map((v) => Math.abs(v))
    .sort((a, b) => a - b);
  const typical = sizes[Math.min(sizes.length - 1, Math.floor(sizes.length * 0.75))] ?? 1;
  const t = Math.max(1, Math.min(niceRound(typical), niceFloor(maxAbs)));
  const classes: MapClass[] = [
    { min: -Infinity, max: -(t + 1), color: strongDown, label: `под −${fmtInt(t)}` },
    { min: -t, max: -1, color: down, label: t === 1 ? "−1" : `−${fmtInt(t)} до −1` },
    { min: 0, max: 0, color: same, label: "0" },
    { min: 1, max: t, color: up, label: t === 1 ? "+1" : `+1 до +${fmtInt(t)}` },
    { min: t + 1, max: Infinity, color: strongUp, label: `над +${fmtInt(t)}` },
  ];
  return { kind: "diverging", classes: maxAbs <= t ? classes.slice(1, 4) : classes };
}

export function classOf(scale: ClassScale, value: number): MapClass | null {
  return scale.classes.find((c) => value >= c.min && value <= c.max) ?? null;
}
