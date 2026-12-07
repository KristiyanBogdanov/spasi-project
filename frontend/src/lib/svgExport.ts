/**
 * Stand-alone SVG documents for export (FR-X03). Every piece of text goes through `esc`;
 * nothing unescaped ever enters the document. PNG is produced by rasterising the same SVG.
 */
import { colors, textOn } from "./colors";
import type { MapClass } from "./classBreaks";

const FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif";

export function esc(text: unknown): string {
  return (
    String(text ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;")
      // control characters are not allowed in XML 1.0
      // eslint-disable-next-line no-control-regex
      .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, "")
  );
}

export interface FigureMeta {
  title: string;
  /** Unit, version and precision, filters - one entry per line under the title. */
  lines: string[];
  /** Notes about unknown values, gaps and limits. */
  notes: string[];
  /** Data source, licence, boundaries attribution and the revision. */
  source: string[];
}

export interface LegendItem {
  label: string;
  color: string;
  hatch?: boolean;
  marker?: "square" | "line";
}

function wrap(text: string, max: number): string[] {
  const words = text.split(/\s+/);
  const out: string[] = [];
  let line = "";
  for (const w of words) {
    if ((line + " " + w).trim().length > max && line) {
      out.push(line);
      line = w;
    } else {
      line = (line + " " + w).trim();
    }
  }
  if (line) out.push(line);
  return out;
}

const HATCH_DEF =
  `<pattern id="exp-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">` +
  `<rect width="6" height="6" fill="${colors.surface}"/><line x1="0" y1="0" x2="0" y2="6" stroke="${colors.zeroHatch}" stroke-width="2"/></pattern>`;

function legendSvg(items: LegendItem[], x: number, y: number, width: number): { svg: string; height: number } {
  let cx = x;
  let cy = y;
  let svg = "";
  for (const item of items) {
    const w = 26 + item.label.length * 6.6;
    if (cx + w > x + width && cx > x) {
      cx = x;
      cy += 20;
    }
    const fill = item.hatch ? "url(#exp-hatch)" : item.color;
    svg +=
      item.marker === "line"
        ? `<line x1="${cx}" y1="${cy + 6}" x2="${cx + 14}" y2="${cy + 6}" stroke="${item.color}" stroke-width="3"/>`
        : `<rect x="${cx}" y="${cy}" width="14" height="12" fill="${fill}" stroke="${colors.axis}" stroke-width="0.5"/>`;
    svg += `<text x="${cx + 19}" y="${cy + 10}" font-size="11" fill="${colors.textSecondary}">${esc(item.label)}</text>`;
    cx += w + 10;
  }
  return { svg, height: items.length ? cy - y + 22 : 0 };
}

/** Put a rendered body (chart or map) into a document with title, scope, legend, notes and source. */
export function composeFigure(
  meta: FigureMeta,
  body: { inner: string; width: number; height: number },
  legend: LegendItem[] = [],
): { svg: string; width: number; height: number } {
  const pad = 20;
  const width = Math.max(480, Math.round(body.width) + pad * 2);
  const textWidth = Math.floor((width - pad * 2) / 6.2);
  let y = pad + 16;
  let out = `<text x="${pad}" y="${y}" font-size="16" font-weight="600" fill="${colors.text}">${esc(meta.title)}</text>`;
  for (const line of meta.lines.flatMap((l) => wrap(l, textWidth))) {
    y += 17;
    out += `<text x="${pad}" y="${y}" font-size="11.5" fill="${colors.textSecondary}">${esc(line)}</text>`;
  }
  y += 14;
  out += `<g transform="translate(${pad},${y})">${body.inner}</g>`;
  y += body.height + 12;
  const lg = legendSvg(legend, pad, y, width - pad * 2);
  out += lg.svg;
  y += lg.height;
  for (const line of [...meta.notes, ...meta.source].flatMap((l) => wrap(l, textWidth))) {
    y += 15;
    out += `<text x="${pad}" y="${y}" font-size="10.5" fill="${colors.textSecondary}">${esc(line)}</text>`;
  }
  const height = y + pad;
  const svg =
    `<?xml version="1.0" encoding="UTF-8"?>` +
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" font-family="${FONT}">` +
    `<defs>${HATCH_DEF}</defs><rect width="${width}" height="${height}" fill="${colors.surface}"/>${out}</svg>`;
  return { svg, width, height };
}

/** Strip the XML header and outer size of an SVG produced by the chart library so it can be nested. */
export function embeddable(svg: string, width: number, height: number): string {
  const body = svg.replace(/<\?xml[^>]*\?>/, "").replace(/<!DOCTYPE[^>]*>/i, "");
  return body.replace(/<svg\b([^>]*)>/, (_m, attrs: string) => {
    const viewBox = /viewBox="[^"]*"/.exec(attrs)?.[0] ?? `viewBox="0 0 ${width} ${height}"`;
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" ${viewBox}>`;
  });
}

type Position = number[];
interface Geometry {
  type: string;
  coordinates: unknown;
}
export interface MapFeature {
  properties: { code: string; name: string };
  geometry: Geometry;
}

export type FeatureStyle = { kind: "class"; cls: MapClass } | { kind: "zero" } | { kind: "nodata" };

function rings(geometry: Geometry): Position[][] {
  if (geometry.type === "Polygon") return geometry.coordinates as Position[][];
  if (geometry.type === "MultiPolygon") return (geometry.coordinates as Position[][][]).flat();
  return [];
}

/**
 * Map body: a simple projection that scales longitude by the cosine of the mean latitude.
 * It is built from the same GeoJSON and the same classes as the interactive map - no screenshot.
 */
export function mapBody(
  features: MapFeature[],
  styleOf: (code: string) => FeatureStyle,
  width = 760,
  selected?: string | null,
): { inner: string; width: number; height: number } {
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const f of features) {
    for (const ring of rings(f.geometry)) {
      for (const [lon, lat] of ring) {
        minX = Math.min(minX, lon);
        maxX = Math.max(maxX, lon);
        minY = Math.min(minY, lat);
        maxY = Math.max(maxY, lat);
      }
    }
  }
  if (!Number.isFinite(minX)) return { inner: "", width, height: 40 };
  const k = Math.cos(((minY + maxY) / 2) * (Math.PI / 180));
  const scale = width / ((maxX - minX) * k || 1);
  const height = Math.max(40, Math.round((maxY - minY) * scale));
  const px = (lon: number) => ((lon - minX) * k * scale).toFixed(1);
  const py = (lat: number) => ((maxY - lat) * scale).toFixed(1);
  let inner = "";
  for (const f of features) {
    const style = styleOf(f.properties.code);
    const fill = style.kind === "class" ? style.cls.color : style.kind === "zero" ? "url(#exp-hatch)" : colors.noData;
    const d = rings(f.geometry)
      .map((ring) => "M" + ring.map(([lon, lat]) => `${px(lon)},${py(lat)}`).join("L") + "Z")
      .join("");
    const isSelected = selected === f.properties.code;
    inner +=
      `<path d="${d}" fill="${fill}" fill-rule="evenodd" stroke="${isSelected ? colors.selected : colors.surface}" ` +
      `stroke-width="${isSelected ? 2 : 1}"><title>${esc(f.properties.name)}</title></path>`;
  }
  return { inner, width, height };
}

export function mapLegend(classes: MapClass[], zeroLabel: string, noDataLabel: string | null): LegendItem[] {
  const items: LegendItem[] = classes.map((c) => ({ label: c.label, color: c.color }));
  items.push({ label: zeroLabel, color: colors.surface, hatch: true });
  if (noDataLabel) items.push({ label: noDataLabel, color: colors.noData });
  return items;
}

/** Rasterise an SVG document to a real PNG (not a renamed SVG). */
export async function svgToPng(svg: string, width: number, height: number, scale = 2): Promise<Blob> {
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml;charset=utf-8" }));
  try {
    const img = new Image();
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error("svg render failed"));
      img.src = url;
    });
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("canvas unavailable");
    ctx.fillStyle = colors.surface;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    return await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("png encode failed"))), "image/png"),
    );
  } finally {
    URL.revokeObjectURL(url);
  }
}

export { textOn };
