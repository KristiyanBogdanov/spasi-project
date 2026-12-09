import { describe, expect, it } from 'vitest';
import { lineRange, placeLabel } from '../../src/charts/markPlacement';

const grid = { left: 56, right: 1134, top: 10, bottom: 226 };

describe('mark label placement', () => {
  it('prefers above and flips below at the top edge', () => {
    expect(placeLabel({ x: 500, y: 120 }, { w: 120, h: 18 }, grid, 'above').side).toBe('above');
    const p = placeLabel({ x: 500, y: 20 }, { w: 120, h: 18 }, grid, 'above');
    expect(p.side).toBe('below');
    expect(p.box.y0).toBeGreaterThanOrEqual(grid.top);
  });
  it('right-aligns near the right edge and left-aligns near the left edge', () => {
    const r = placeLabel({ x: 1130, y: 120 }, { w: 120, h: 18 }, grid, 'above');
    expect(r.align).toBe('right');
    expect(r.box.x1).toBeLessThanOrEqual(1136);
    expect(placeLabel({ x: 60, y: 120 }, { w: 120, h: 18 }, grid, 'above').align).toBe('left');
    expect(placeLabel({ x: 500, y: 120 }, { w: 120, h: 18 }, grid, 'above').align).toBe('center');
  });
  it('flips to the other side of the line when the box would cross it', () => {
    // a line rising to the right through the area below the point
    const line: [number, number][] = [[400, 200], [500, 120], [560, 60]];
    expect(lineRange(line, 440, 560)).toEqual([60, 168]);
    const l: [number, number][] = [[380, 120], [500, 120], [520, 140], [600, 150]];
    const p = placeLabel({ x: 500, y: 120 }, { w: 120, h: 18 }, grid, 'below', [l]);
    const r = lineRange(l, p.box.x0, p.box.x1)!;
    expect(p.box.y1 < r[0] - 2 || p.box.y0 > r[1] + 2).toBe(true); // clear of the line (flipped or re-aligned)
    // with the centred position below blocked and no alignment escape, it flips above
    const wide = placeLabel({ x: 500, y: 120 }, { w: 300, h: 18 }, grid, 'below', [[[300, 150], [500, 120], [700, 150]]]);
    expect(wide.side).toBe('above');
  });
  it('avoids another label', () => {
    const other = { x0: 440, y0: 130, x1: 560, y1: 150 };
    expect(placeLabel({ x: 500, y: 120 }, { w: 120, h: 18 }, grid, 'below', [], [other]).side).toBe('above');
  });
});

describe('mark label placement when both sides touch the line', () => {
  it('moves the box clear of the line instead of overlapping it', () => {
    // the line passes just above and just below the point
    const line: [number, number][] = [[300, 95], [400, 95], [500, 120], [560, 150], [700, 150]];
    const p = placeLabel({ x: 500, y: 120 }, { w: 120, h: 18 }, grid, 'below', [line]);
    const r = lineRange(line, p.box.x0, p.box.x1)!;
    expect(p.box.y1 < r[0] || p.box.y0 > r[1]).toBe(true);
    expect(p.box.y0).toBeGreaterThanOrEqual(grid.top);
    expect(p.box.y1).toBeLessThanOrEqual(grid.bottom);
  });
});
