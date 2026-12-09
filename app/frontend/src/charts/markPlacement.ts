// Placement of the b / v mark labels on trend lines (FIX_SPEC_1 A3): inside the plot, off the line, off each other.
export interface Box { x0: number; y0: number; x1: number; y1: number }
export interface Grid { left: number; right: number; top: number; bottom: number }
export type Side = 'above' | 'below';
export type Align = 'left' | 'center' | 'right';
export interface Placement { side: Side; align: Align; box: Box }

/** Vertical distance between the point and the label box (marker radius 6 + 6 px). */
export const MARK_GAP = 12;
/** Horizontal overhang when a label is aligned to the point (as in the prototype). */
export const MARK_OVERHANG = 6;

/** Min/max y of a polyline (pixel points sorted by x) over [x0, x1]; null if it does not reach the range. */
export function lineRange(points: [number, number][], x0: number, x1: number): [number, number] | null {
  let lo = Infinity;
  let hi = -Infinity;
  const add = (y: number) => {
    lo = Math.min(lo, y);
    hi = Math.max(hi, y);
  };
  for (let k = 0; k < points.length - 1; k += 1) {
    const [ax, ay] = points[k];
    const [bx, by] = points[k + 1];
    if (bx < x0 || ax > x1 || bx === ax) continue;
    const yAt = (x: number) => ay + ((by - ay) * (x - ax)) / (bx - ax);
    add(yAt(Math.max(ax, x0)));
    add(yAt(Math.min(bx, x1)));
  }
  for (const [x, y] of points) if (x >= x0 && x <= x1) add(y);
  return lo === Infinity ? null : [lo, hi];
}

const overlaps = (a: Box, b: Box) => !(a.x1 <= b.x0 || b.x1 <= a.x0 || a.y1 <= b.y0 || b.y1 <= a.y0);

/**
 * Prefer ``prefer``; the box may move further from its point (``dy``) to clear the line (``lines``: pixel polylines)
 * and the other labels (``avoid``), but never leaves the grid. Alignments tried: centred, right-aligned to the point,
 * left-aligned to the point (only those that fit horizontally). If nothing is free, the least bad candidate wins.
 */
export function placeLabel(pt: { x: number; y: number }, size: { w: number; h: number }, grid: Grid, prefer: Side,
  lines: [number, number][][] = [], avoid: Box[] = []): Placement {
  const aligns: [Align, number][] = [
    ['center', pt.x - size.w / 2],
    ['right', pt.x + MARK_OVERHANG - size.w],
    ['left', pt.x - MARK_OVERHANG],
  ];
  const fitsX = (x0: number) => x0 >= grid.left - MARK_OVERHANG && x0 + size.w <= grid.right + MARK_OVERHANG;
  const xs = aligns.filter(([, x0]) => fitsX(x0));
  if (!xs.length) xs.push(pt.x + size.w / 2 > grid.right ? aligns[1] : aligns[2]);
  const lineHit = (b: Box) => lines.map((l) => lineRange(l, b.x0, b.x1)).filter((r): r is [number, number] => !!r && !(r[1] < b.y0 - 2 || r[0] > b.y1 + 2));
  let best: (Placement & { score: number }) | null = null;
  const sides: Side[] = [prefer, prefer === 'above' ? 'below' : 'above'];
  sides.forEach((side, si) => {
    xs.forEach(([align, x0], ai) => {
      let y0 = side === 'above' ? pt.y - MARK_GAP - size.h : pt.y + MARK_GAP;
      // push the box away from the line and the other labels (up when above, down when below), a few rounds
      for (let round = 0; round < 4; round += 1) {
        const box: Box = { x0, y0, x1: x0 + size.w, y1: y0 + size.h };
        const hits = lineHit(box).map(([lo, hi]) => (side === 'above' ? lo : hi));
        for (const a of avoid) if (overlaps(a, box)) hits.push(side === 'above' ? a.y0 : a.y1);
        if (!hits.length) break;
        y0 = side === 'above' ? Math.min(...hits) - 3 - size.h : Math.max(...hits) + 3;
      }
      const box: Box = { x0, y0, x1: x0 + size.w, y1: y0 + size.h };
      let score = 0;
      if (box.y0 < grid.top || box.y1 > grid.bottom) score += 8; // clipped: worst
      score += lineHit(box).length * 4;
      if (avoid.some((a) => overlaps(a, box))) score += 4;
      const base = side === 'above' ? pt.y - MARK_GAP - size.h : pt.y + MARK_GAP;
      // flipping (0.5) is preferred to moving away from the point (1 per 10 px); centred alignment first
      score += Math.abs(y0 - base) / 10 + si * 0.5 + ai * 0.1;
      if (!best || score < best.score) best = { side, align, box, score };
    });
  });
  const b = best as unknown as Placement & { score: number };
  return { side: b.side, align: b.align, box: b.box };
}

let ctx: CanvasRenderingContext2D | null | undefined;

/** Width of "**4 343** · 21.08.2025" at 13 px (canvas measurement, estimate without a canvas). */
export function markLabelWidth(num: string, rest: string, font: string): number {
  if (ctx === undefined) {
    try {
      ctx = document.createElement('canvas').getContext('2d');
    } catch {
      ctx = null;
    }
  }
  if (!ctx) return num.length * 8 + rest.length * 7;
  ctx.font = `700 13px ${font}`;
  const a = ctx.measureText(num).width;
  ctx.font = `400 13px ${font}`;
  return a + ctx.measureText(' ' + rest).width;
}
