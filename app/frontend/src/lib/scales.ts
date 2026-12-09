// Map classes (spec §11.5, design BgMap.dc.html). Copy and colours exactly as designed.
export type ScaleName = 'count' | 'sports' | 'dsports' | 'sport' | 'dcount' | 'dsport' | 'change' | 'sportchange' | 'dchange' | 'dsportchange';

export const HATCH = 'hatch';
const B = ['#dbe6fd', '#a8c3f7', '#6b97ee', '#2f62d6', '#143b9e'];
const DIV = ['#c2410c', '#f8b48a', '#eceef2', '#a7ddd5', '#3fb3a4', '#0f766e'];
const DIV5 = ['#c2410c', '#f8b48a', '#eceef2', '#a7ddd5', '#0f766e'];
const INF = 1e9;

export interface Scale {
  cuts: [number, number][];
  labels: string[];
  colors: string[]; // HATCH = hatched white
  signed: boolean;
}

export const SCALES: Record<ScaleName, Scale> = {
  count: { cuts: [[0, 0], [1, 2], [3, 9], [10, 24], [25, 99], [100, INF]], labels: ['0', '1–2', '3–9', '10–24', '25–99', '100+'], colors: [HATCH, ...B], signed: false },
  sports: { cuts: [[0, 0], [1, 1], [2, 4], [5, 9], [10, 19], [20, INF]], labels: ['0', '1', '2–4', '5–9', '10–19', '20+'], colors: [HATCH, ...B], signed: false },
  // districts have 19–107 sports: own classes (FIX_SPEC_1 A2); no hatch, no district has 0
  dsports: { cuts: [[0, 29], [30, 39], [40, 49], [50, 69], [70, INF]], labels: ['до 29', '30–39', '40–49', '50–69', '70+'], colors: B, signed: false },
  sport: { cuts: [[0, 0], [1, 1], [2, 4], [5, 9], [10, INF]], labels: ['0', '1', '2–4', '5–9', '10+'], colors: ['#eef0f3', B[0], B[1], B[3], B[4]], signed: false },
  dsport: { cuts: [[0, 0], [1, 4], [5, 9], [10, 24], [25, INF]], labels: ['0', '1–4', '5–9', '10–24', '25+'], colors: ['#eef0f3', B[0], B[1], B[3], B[4]], signed: false },
  dcount: { cuts: [[0, 49], [50, 99], [100, 199], [200, 499], [500, INF]], labels: ['до 49', '50–99', '100–199', '200–499', '500+'], colors: B, signed: false },
  change: { cuts: [[-INF, -3], [-2, -1], [0, 0], [1, 2], [3, 9], [10, INF]], labels: ['−3 и по-малко', '−2 до −1', '0', '+1 до +2', '+3 до +9', '+10 и повече'], colors: DIV, signed: true },
  sportchange: { cuts: [[-INF, -2], [-1, -1], [0, 0], [1, 1], [2, INF]], labels: ['−2 и по-малко', '−1', '0', '+1', '+2 и повече'], colors: DIV5, signed: true },
  dsportchange: { cuts: [[-INF, -3], [-2, -1], [0, 0], [1, 2], [3, INF]], labels: ['−3 и по-малко', '−2 до −1', '0', '+1 до +2', '+3 и повече'], colors: DIV5, signed: true },
  dchange: { cuts: [[-INF, -3], [-2, -1], [0, 0], [1, 9], [10, 49], [50, INF]], labels: ['−3 и по-малко', '−2 до −1', '0', '+1 до +9', '+10 до +49', '+50 и повече'], colors: DIV, signed: true },
};

/** Class index of a value; -1 = hatched "без клубове" (zero in both versions on a change scale). */
export function classOf(scale: ScaleName, value: number, zero = false): number {
  if (zero) return -1;
  return SCALES[scale].cuts.findIndex(([a, b]) => value >= a && value <= b);
}

export function colorOf(scale: ScaleName, value: number, zero = false): string {
  const k = classOf(scale, value, zero);
  return k < 0 ? HATCH : SCALES[scale].colors[k];
}

export interface LegendEntry { label: string; color: string; count: number }

/** Legend with unit counts per class; "без клубове (N)" is the last item when used. */
export function legendOf(scale: ScaleName, values: number[], zeros: boolean[] | null): LegendEntry[] {
  const sc = SCALES[scale];
  const counts = sc.labels.map(() => 0);
  let hatched = 0;
  values.forEach((v, i) => {
    const k = classOf(scale, v, !!zeros?.[i]);
    if (k < 0) hatched += 1;
    else if (k >= 0) counts[k] += 1;
  });
  const out = sc.labels.map((label, i) => ({ label: `${label} (${counts[i]})`, color: sc.colors[i], count: counts[i] }));
  if (zeros) out.push({ label: `без клубове (${hatched})`, color: HATCH, count: hatched });
  return out;
}

/** Fill darkened for hover (brightness .93). */
export function darken(hex: string, f = 0.93): string {
  const n = parseInt(hex.slice(1), 16);
  const r = Math.round(((n >> 16) & 255) * f);
  const g = Math.round(((n >> 8) & 255) * f);
  const b = Math.round((n & 255) * f);
  return '#' + ((1 << 24) | (r << 16) | (g << 8) | b).toString(16).slice(1);
}
