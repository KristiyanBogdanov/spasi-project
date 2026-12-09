// PNG export: a clean image, not a screenshot of the card (spec §12.7).
// 1200 px wide at 2× pixel ratio, white, padding 36/40/28; title, subtitle, chart, legend, rule, source, wordmark.
import { echarts, FONT, type EChartsOption } from '../charts/echarts';
import { downloadBlob } from './csv';

export const PNG_W = 1200;
export const PNG_INNER = 1120;
export const S = 2;
const INK = '#14171f';
const MUTED = '#5b6270';

export interface PngLegendItem { label: string; color?: string; hatch?: boolean; dashed?: boolean }
export interface PngSpec {
  title: string;
  subtitle: string;
  filename: string;
  versionDisplay: string; // e.g. 25.09.2026
  body: () => Promise<HTMLCanvasElement>; // drawn at 2× for a CSS width of PNG_INNER
  legend?: { title?: string; items: PngLegendItem[] };
  map?: boolean; // adds the NSI line
  boundaries?: { version: string; asOf: string };
}

export async function fontsReady(): Promise<void> {
  try {
    await Promise.all([document.fonts.load(`400 14px Onest`), document.fonts.load(`600 14px Onest`), document.fonts.load(`700 26px Onest`)]);
  } catch {
    /* system font fallback */
  }
}

export function hatchPattern(ctx: CanvasRenderingContext2D): CanvasPattern | string {
  const c = document.createElement('canvas');
  c.width = 5 * S;
  c.height = 5 * S;
  const g = c.getContext('2d')!;
  g.fillStyle = '#ffffff';
  g.fillRect(0, 0, c.width, c.height);
  g.strokeStyle = '#9aa1ad';
  g.lineWidth = 1.2 * S;
  g.beginPath();
  for (let k = -1; k <= 1; k += 1) {
    g.moveTo(k * c.width, c.height);
    g.lineTo(k * c.width + c.width, 0);
  }
  g.stroke();
  return ctx.createPattern(c, 'repeat') ?? '#ffffff';
}

function wrap(ctx: CanvasRenderingContext2D, text: string, width: number): string[] {
  const words = text.split(' ');
  const lines: string[] = [];
  let line = '';
  for (const w of words) {
    const t = line ? line + ' ' + w : w;
    if (ctx.measureText(t).width > width && line) {
      lines.push(line);
      line = w;
    } else line = t;
  }
  if (line) lines.push(line);
  return lines;
}

function legendLayout(ctx: CanvasRenderingContext2D, legend: NonNullable<PngSpec['legend']>, width: number) {
  ctx.font = `400 ${13 * S}px ${FONT}`;
  const items: { x: number; y: number; it?: PngLegendItem; title?: string }[] = [];
  let x = 0;
  let y = 0;
  const rowH = 22 * S;
  if (legend.title) {
    ctx.font = `600 ${13 * S}px ${FONT}`;
    items.push({ x, y, title: legend.title });
    x += ctx.measureText(legend.title).width + 16 * S;
    ctx.font = `400 ${13 * S}px ${FONT}`;
  }
  for (const it of legend.items) {
    const w = 16 * S + 6 * S + ctx.measureText(it.label).width;
    if (x + w > width * S && x > 0) {
      x = 0;
      y += rowH;
    }
    items.push({ x, y, it });
    x += w + 16 * S;
  }
  return { items, height: y + rowH };
}

export async function exportPng(spec: PngSpec): Promise<void> {
  await fontsReady();
  const body = await spec.body();
  const probe = document.createElement('canvas').getContext('2d')!;
  const pad = { t: 36 * S, x: 40 * S, b: 28 * S };
  const inner = PNG_INNER * S;
  const leg = spec.legend && spec.legend.items.length ? legendLayout(probe, spec.legend, PNG_INNER) : null;
  probe.font = `400 ${12.5 * S}px ${FONT}`;
  const src = [`Източник: Регистър на спортните клубове, Министерство на младежта и спорта, data.egov.bg, версия ${spec.versionDisplay}.`];
  if (spec.map) {
    const b = spec.boundaries ?? { version: '2024.1', asOf: '31.12.2024' };
    src.push(`Географски данни: НСИ — Национален регистър на населените места; административни граници, версия ${b.version}, към ${b.asOf} г.`);
  }
  const srcLines = src.flatMap((s) => wrap(probe, s, inner - 140 * S));
  const lineH = 12.5 * 1.5 * S;
  const titleH = 26 * 1.25 * S;
  const subH = 15 * 1.4 * S;
  const height = pad.t + titleH + 4 * S + subH + 18 * S + body.height + (leg ? 18 * S + leg.height : 0) + 18 * S + 14 * S + srcLines.length * lineH + pad.b;
  const c = document.createElement('canvas');
  c.width = PNG_W * S;
  c.height = Math.ceil(height);
  const ctx = c.getContext('2d')!;
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.textBaseline = 'top';
  let y = pad.t;
  ctx.fillStyle = INK;
  ctx.font = `700 ${26 * S}px ${FONT}`;
  ctx.fillText(spec.title, pad.x, y);
  y += titleH + 4 * S;
  ctx.fillStyle = MUTED;
  ctx.font = `400 ${15 * S}px ${FONT}`;
  ctx.fillText(spec.subtitle, pad.x, y);
  y += subH + 18 * S;
  ctx.drawImage(body, pad.x, y, inner, body.height * (inner / body.width));
  y += body.height * (inner / body.width);
  if (leg && spec.legend) {
    y += 18 * S;
    ctx.textBaseline = 'middle';
    for (const p of leg.items) {
      const cy = y + p.y + 8 * S;
      if (p.title) {
        ctx.fillStyle = INK;
        ctx.font = `600 ${13 * S}px ${FONT}`;
        ctx.fillText(p.title, pad.x + p.x, cy);
        continue;
      }
      const it = p.it!;
      const sx = pad.x + p.x;
      ctx.fillStyle = it.hatch ? hatchPattern(ctx) : it.color ?? '#cccccc';
      roundRect(ctx, sx, cy - 6 * S, 16 * S, 12 * S, 3 * S);
      ctx.fill();
      ctx.strokeStyle = it.hatch ? '#9aa1ad' : 'rgba(20,23,31,.12)';
      ctx.lineWidth = 1 * S;
      if (it.dashed) {
        ctx.setLineDash([3 * S, 2 * S]);
        ctx.strokeStyle = it.color ?? INK;
      }
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = '#4b5260';
      ctx.font = `400 ${13 * S}px ${FONT}`;
      ctx.fillText(it.label, sx + 22 * S, cy);
    }
    y += leg.height;
    ctx.textBaseline = 'top';
  }
  y += 18 * S;
  ctx.fillStyle = '#e4e6eb';
  ctx.fillRect(pad.x, y, inner, 1 * S);
  y += 14 * S;
  ctx.fillStyle = MUTED;
  ctx.font = `400 ${12.5 * S}px ${FONT}`;
  srcLines.forEach((l, i) => ctx.fillText(l, pad.x, y + i * lineH));
  ctx.font = `700 ${12.5 * S}px ${FONT}`;
  const bgW = (() => {
    ctx.font = `500 ${12.5 * S}px ${FONT}`;
    return ctx.measureText(' BG').width;
  })();
  ctx.font = `700 ${12.5 * S}px ${FONT}`;
  const saW = ctx.measureText('SportAtlas').width;
  const rx = pad.x + inner - bgW - saW;
  ctx.fillStyle = INK;
  ctx.fillText('SportAtlas', rx, y);
  ctx.font = `500 ${12.5 * S}px ${FONT}`;
  ctx.fillStyle = MUTED;
  ctx.fillText(' BG', rx + saW, y);
  const blob: Blob = await new Promise((res) => c.toBlob((b) => res(b!), 'image/png'));
  downloadBlob(spec.filename, blob);
}

export function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number | number[]): void {
  ctx.beginPath();
  ctx.roundRect(x, y, Math.max(0, w), Math.max(0, h), r);
}

/** Render an ECharts option off-screen at export size and return the canvas. */
export async function echartsBody(option: EChartsOption, height: number, width = PNG_INNER,
  after?: (chart: ReturnType<typeof echarts.init>) => EChartsOption): Promise<HTMLCanvasElement> {
  const div = document.createElement('div');
  div.style.cssText = `position:fixed;left:-10000px;top:0;width:${width}px;height:${height}px`;
  document.body.appendChild(div);
  const chart = echarts.init(div, null, { renderer: 'canvas', devicePixelRatio: S, width, height });
  try {
    chart.setOption({ ...option, animation: false });
    if (after) chart.setOption(after(chart));
    const url = chart.getDataURL({ type: 'png', pixelRatio: S, backgroundColor: '#ffffff' });
    const img = new Image();
    await new Promise<void>((res, rej) => {
      img.onload = () => res();
      img.onerror = () => rej(new Error('image'));
      img.src = url;
    });
    const c = document.createElement('canvas');
    c.width = width * S;
    c.height = height * S;
    c.getContext('2d')!.drawImage(img, 0, 0, c.width, c.height);
    return c;
  } finally {
    chart.dispose();
    div.remove();
  }
}

/** A blank 2× canvas for hand-drawn bodies (lists, heatmap). */
export function canvasBody(height: number, draw: (ctx: CanvasRenderingContext2D) => void, width = PNG_INNER): HTMLCanvasElement {
  const c = document.createElement('canvas');
  c.width = width * S;
  c.height = Math.ceil(height * S);
  const ctx = c.getContext('2d')!;
  ctx.scale(S, S);
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, width, height);
  ctx.textBaseline = 'middle';
  draw(ctx);
  return c;
}

export function ellipsize(ctx: CanvasRenderingContext2D, text: string, max: number): string {
  if (ctx.measureText(text).width <= max) return text;
  let t = text;
  while (t.length > 1 && ctx.measureText(t + '…').width > max) t = t.slice(0, -1);
  return t + '…';
}
