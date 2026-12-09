// Canvas versions of the HTML bar lists for PNG export (spec §11.6.1: same export path).
import { FONT } from '../charts/echarts';
import { dcol, fmt, sgn } from './format';
import { canvasBody, ellipsize, PNG_INNER, roundRect } from './png';

const ROW = 30;

export function rankListBody(rows: { name: string; value: number }[], labelW: number): HTMLCanvasElement {
  const lw = labelW + 80;
  const mx = Math.max(1, ...rows.map((r) => r.value));
  return canvasBody(rows.length * ROW + 4, (ctx) => {
    const barX = lw + 12;
    const barW = PNG_INNER - barX - 12 - 60;
    rows.forEach((r, i) => {
      const cy = i * ROW + 15;
      ctx.font = `400 15px ${FONT}`;
      ctx.fillStyle = '#14171f';
      ctx.textAlign = 'left';
      ctx.fillText(ellipsize(ctx, r.name, lw), 0, cy);
      ctx.fillStyle = '#1d4ed8';
      roundRect(ctx, barX, cy - 7, Math.max(2, (r.value / mx) * barW), 14, [0, 4, 4, 0]);
      ctx.fill();
      ctx.font = `600 15px ${FONT}`;
      ctx.fillStyle = '#14171f';
      ctx.textAlign = 'right';
      ctx.fillText(fmt(r.value), PNG_INNER, cy);
    });
  });
}

export function divergingListBody(up: { name: string; d: number }[], down: { name: string; d: number }[], labelW: number): HTMLCanvasElement {
  const rows = [...up, ...down];
  const lw = labelW + 80;
  const maxPos = Math.max(0, ...rows.map((r) => r.d));
  const maxNeg = Math.max(0, ...rows.map((r) => -r.d));
  const span = Math.max(1, maxPos + maxNeg);
  const divider = up.length > 0 && down.length > 0 ? 10 : 0;
  return canvasBody(rows.length * ROW + divider + 4, (ctx) => {
    const barX = lw + 12;
    const barW = PNG_INNER - barX - 12 - 60;
    const zero = barX + ((maxNeg / span) * 0.96 + (maxNeg ? 0.02 : 0)) * barW;
    let y = 0;
    rows.forEach((r, i) => {
      if (i === up.length && divider) {
        ctx.fillStyle = '#eceef2';
        ctx.fillRect(0, y + 4, PNG_INNER, 1);
        y += divider;
      }
      const cy = y + 15;
      ctx.font = `400 15px ${FONT}`;
      ctx.fillStyle = '#14171f';
      ctx.textAlign = 'left';
      ctx.fillText(ellipsize(ctx, r.name, lw), 0, cy);
      ctx.fillStyle = '#c9ced8';
      ctx.fillRect(zero, cy - 13, 1, 26);
      const w = Math.max((Math.abs(r.d) / span) * 0.96 * barW, r.d === 0 ? 0 : 2);
      ctx.fillStyle = r.d >= 0 ? '#0d9488' : '#ea580c';
      if (r.d >= 0) roundRect(ctx, zero, cy - 7, w, 14, [0, 4, 4, 0]);
      else roundRect(ctx, zero - w, cy - 7, w, 14, [4, 0, 0, 4]);
      ctx.fill();
      ctx.font = `600 15px ${FONT}`;
      ctx.fillStyle = dcol(r.d);
      ctx.textAlign = 'right';
      ctx.fillText(sgn(r.d), PNG_INNER, cy);
      y += ROW;
    });
  });
}
