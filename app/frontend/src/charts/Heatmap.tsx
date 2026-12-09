// „Спортове по области“: district × 12 sports, % of the district's clubs (spec §12.3, A.10).
import { Link } from 'react-router';
import type { Heatmap as HeatmapData } from '../api/hooks';
import { fmt } from '../lib/format';
import { canvasBody, ellipsize, PNG_INNER, roundRect } from '../lib/png';
import { FONT } from './echarts';

export const HEAT_COLORS = ['#eef3fe', '#c7d8fb', '#8db0f4', '#4a7fe6', '#1d4ed8', '#143b9e'];
export const HEAT_LEGEND = [['под 2', HEAT_COLORS[0]], ['2–4', HEAT_COLORS[1]], ['5–9', HEAT_COLORS[2]], ['10–19', HEAT_COLORS[3]], ['20–29', HEAT_COLORS[4]], ['30+', HEAT_COLORS[5]]];

export function heatClass(r: number): number {
  return r < 2 ? 0 : r < 5 ? 1 : r < 10 ? 2 : r < 20 ? 3 : r < 30 ? 4 : 5;
}

export function cellOf(n: number, total: number) {
  const r = total ? Math.round((n / total) * 100) : 0;
  if (n === 0) return { text: '–', bg: '#ffffff', fg: '#9aa1ad', r };
  return { text: String(r), bg: HEAT_COLORS[heatClass(r)], fg: r >= 20 ? '#ffffff' : '#14171f', r };
}

export function HeatLegend() {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 12, color: '#5b6270' }}>
      {HEAT_LEGEND.map(([l, c]) => (
        <span key={l} style={{ display: 'inline-flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
          <span style={{ width: 34, height: 12, borderRadius: 2, background: c, boxShadow: 'inset 0 0 0 1px rgba(20,23,31,.08)' }} />
          {l}
        </span>
      ))}
    </div>
  );
}

export function HeatTable({ data, linkTo }: { data: HeatmapData; linkTo: (p: string) => string }) {
  return (
    <div className="tscroll">
      <table className="heat" aria-label="Спортове по области, % от клубовете в областта">
        <thead>
          <tr>
            <th className="stick" style={{ textAlign: 'left', width: 150 }}>Област</th>
            <th style={{ textAlign: 'right', width: 56 }}>Клубове</th>
            {data.sport_names.map((s) => (
              <th key={s.slug} className="sp" title={s.name}>{s.short}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((r) => (
            <tr key={r.district}>
              <th className="stick nmcell">
                <Link className="nm lk" to={linkTo('/oblast/' + r.district)}>{r.name}</Link>
              </th>
              <td className="tot num">{fmt(r.clubs)}</td>
              {r.values.map((n, k) => {
                const c = cellOf(n, r.clubs);
                return (
                  <td key={k} className="cell num" style={{ background: c.bg, color: c.fg }} title={`${r.name}, ${data.sport_names[k].name}: ${fmt(n)} от ${fmt(r.clubs)} клуба`}>
                    {c.text}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Canvas version of the heatmap for the PNG export. */
export function heatmapBody(data: HeatmapData): HTMLCanvasElement {
  const headH = 40;
  const rowH = 28;
  const nameW = 170;
  const totW = 64;
  const n = data.sport_names.length;
  const cellW = (PNG_INNER - nameW - totW - 2 * n) / Math.max(1, n);
  return canvasBody(headH + data.rows.length * rowH, (ctx) => {
    ctx.font = `500 12.5px ${FONT}`;
    ctx.fillStyle = '#5b6270';
    ctx.textAlign = 'left';
    ctx.fillText('Област', 8, headH - 10);
    ctx.textAlign = 'right';
    ctx.fillText('Клубове', nameW + totW - 8, headH - 10);
    data.sport_names.forEach((s, k) => {
      const x = nameW + totW + k * (cellW + 2) + cellW / 2;
      ctx.textAlign = 'center';
      ctx.fillStyle = '#14171f';
      const words = s.short.split(' ');
      const lines: string[] = [];
      let line = '';
      for (const w of words) {
        const t = line ? line + ' ' + w : w;
        if (ctx.measureText(t).width > cellW - 4 && line) {
          lines.push(line);
          line = w;
        } else line = t;
      }
      lines.push(line);
      lines.slice(-2).forEach((l, i, arr) => ctx.fillText(ellipsize(ctx, l, cellW - 2), x, headH - 10 - (arr.length - 1 - i) * 14));
    });
    data.rows.forEach((r, i) => {
      const y = headH + i * rowH;
      ctx.textAlign = 'left';
      ctx.fillStyle = '#14171f';
      ctx.font = `500 13px ${FONT}`;
      ctx.fillText(ellipsize(ctx, r.name, nameW - 12), 8, y + rowH / 2);
      ctx.textAlign = 'right';
      ctx.fillStyle = '#5b6270';
      ctx.font = `400 12.5px ${FONT}`;
      ctx.fillText(fmt(r.clubs), nameW + totW - 8, y + rowH / 2);
      r.values.forEach((v, k) => {
        const c = cellOf(v, r.clubs);
        const x = nameW + totW + k * (cellW + 2);
        ctx.fillStyle = c.bg;
        roundRect(ctx, x, y + 1, cellW, rowH - 2, 3);
        ctx.fill();
        ctx.fillStyle = c.fg;
        ctx.textAlign = 'center';
        ctx.fillText(c.text, x + cellW / 2, y + rowH / 2);
      });
    });
  });
}
