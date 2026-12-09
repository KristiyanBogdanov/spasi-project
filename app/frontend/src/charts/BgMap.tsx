// Choropleth of municipalities or districts (spec §11.5) on the NSI boundaries served by the API.
import { useMemo } from 'react';
import { useGeo, type GeoJSON } from '../api/hooks';
import { fmt, sgn } from '../lib/format';
import { classOf, darken, HATCH, legendOf, SCALES, type ScaleName } from '../lib/scales';
import { echarts, type EChartsOption } from './echarts';
import { EChart, TOOLTIP_BASE } from './EChart';
import { SrTable } from '../components/ui';

const registered = new Set<string>();
let hatchCanvas: HTMLCanvasElement | null = null;

function hatch(): { image: HTMLCanvasElement; repeat: 'repeat' } {
  if (!hatchCanvas) {
    const s = 2;
    const c = document.createElement('canvas');
    c.width = 5 * s;
    c.height = 5 * s;
    const g = c.getContext('2d')!;
    g.fillStyle = '#ffffff';
    g.fillRect(0, 0, c.width, c.height);
    g.strokeStyle = '#9aa1ad';
    g.lineWidth = 1.2 * s;
    g.beginPath();
    for (let k = -1; k <= 1; k += 1) {
      g.moveTo(k * c.width, c.height);
      g.lineTo(k * c.width + c.width, 0);
    }
    g.stroke();
    hatchCanvas = c;
  }
  return { image: hatchCanvas, repeat: 'repeat' };
}

function register(name: string, geo: GeoJSON) {
  if (registered.has(name)) return;
  echarts.registerMap(name, geo as never);
  registered.add(name);
}

function bounds(geo: GeoJSON): [[number, number], [number, number]] {
  let x0 = 180, y0 = 90, x1 = -180, y1 = -90;
  const walk = (c: unknown): void => {
    if (Array.isArray(c) && typeof c[0] === 'number') {
      const [x, y] = c as number[];
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    } else if (Array.isArray(c)) c.forEach(walk);
  };
  geo.features.forEach((f) => walk((f.geometry as { coordinates: unknown }).coordinates));
  return [[x0, y1], [x1, y0]];
}

export interface MapSpec {
  level: 'm' | 'd';
  values: Record<string, number>; // per unit code at the level
  zero: Record<string, boolean> | null; // hatched "без клубове"
  scale: ScaleName;
  legendTitle: string;
  selected?: string;
  names: Record<string, string>; // tooltip first line
}

export function buildMapOption(spec: MapSpec, muni: GeoJSON, dist: GeoJSON, interactive = true): EChartsOption {
  register('bg-m', muni);
  register('bg-d', dist);
  // map series sharing a map name are merged by ECharts: the outline layer needs its own name
  register('bg-d-outline', dist);
  const box = bounds(dist);
  const geo = spec.level === 'm' ? muni : dist;
  const signed = SCALES[spec.scale].signed;
  const layout = { left: 0, right: 0, top: 0, bottom: 0, boundingCoords: box, aspectScale: 0.75, roam: false };
  const data = geo.features.map((f) => {
    const code = f.properties.code;
    const v = spec.values[code] ?? 0;
    const z = !!spec.zero?.[code];
    const k = classOf(spec.scale, v, z);
    const col = k < 0 ? HATCH : SCALES[spec.scale].colors[k];
    const area = col === HATCH ? hatch() : col;
    const border = spec.level === 'd' ? (col === HATCH ? '#ffffff' : col) : '#ffffff';
    return {
      name: code,
      value: v,
      zero: z,
      itemStyle: { areaColor: area, borderColor: border, borderWidth: spec.level === 'd' ? 0.6 : 0.6 },
      emphasis: { itemStyle: { areaColor: col === HATCH ? area : darken(col), borderColor: '#14171f', borderWidth: 1.6 } },
    };
  });
  const series: object[] = [
    {
      type: 'map', map: spec.level === 'm' ? 'bg-m' : 'bg-d', nameProperty: 'code', ...layout, z: 2, zlevel: 0,
      selectedMode: false, silent: !interactive, label: { show: false }, data,
      emphasis: { label: { show: false } },
      tooltip: {
        formatter: (p: { name: string; value: number; data: { zero: boolean } }) => {
          const v = p.data?.zero ? 'без клубове' : signed ? sgn(p.value) : fmt(p.value);
          const n = spec.level === 'd' ? 'Област ' + (spec.names[p.name] ?? p.name) : spec.names[p.name] ?? p.name;
          return `<div style="font-weight:600">${escapeHtml(n)}</div><div style="color:#d5d9e1">${spec.legendTitle}: <span style="color:#fff;font-weight:600">${v}</span></div>`;
        },
      },
    },
    {
      type: 'map', map: 'bg-d-outline', nameProperty: 'code', ...layout, silent: true, z: 3, label: { show: false }, tooltip: { show: false },
      itemStyle: { areaColor: 'rgba(0,0,0,0)', borderColor: '#5b6270', borderWidth: 0.8 },
      emphasis: { disabled: true }, select: { disabled: true },
    },
  ];
  if (spec.selected) {
    const src = spec.level === 'm' ? muni : dist;
    const f = src.features.find((x) => x.properties.code === spec.selected);
    if (f) {
      const name = `sel-${spec.level}-${spec.selected}`;
      register(name, { type: 'FeatureCollection', features: [f] });
      series.push({
        type: 'map', map: name, nameProperty: 'code', ...layout, silent: true, z: 4, label: { show: false }, tooltip: { show: false },
        itemStyle: { areaColor: 'rgba(0,0,0,0)', borderColor: '#14171f', borderWidth: 2.6 }, emphasis: { disabled: true },
      });
    }
  }
  return {
    animation: false,
    aria: { enabled: true, label: { description: 'Карта на България: ' + spec.legendTitle } },
    tooltip: interactive ? { ...TOOLTIP_BASE, trigger: 'item', triggerOn: 'mousemove|click', confine: true } : { show: false },
    series,
  };
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);
}

export function MapLegend({ title, entries }: { title: string; entries: { label: string; color: string }[] }) {
  return (
    <div className="legend">
      <span className="lt">{title}</span>
      {entries.map((e) => (
        <span className="li" key={e.label}>
          <span className={'sw' + (e.color === HATCH ? ' hatch' : '')} style={e.color === HATCH ? undefined : { background: e.color }} />
          {e.label}
        </span>
      ))}
    </div>
  );
}

export function useMapGeo() {
  const m = useGeo('municipalities');
  const d = useGeo('districts');
  return { muni: m.data, dist: d.data, isLoading: m.isLoading || d.isLoading, isError: m.isError || d.isError, refetch: () => { m.refetch(); d.refetch(); } };
}

export function mapLegend(spec: MapSpec, codes: string[]) {
  return legendOf(spec.scale, codes.map((c) => spec.values[c] ?? 0), spec.zero ? codes.map((c) => !!spec.zero?.[c]) : null);
}

export function BgMap({ spec, onSelect }: { spec: MapSpec; onSelect?: (code: string) => void }) {
  const { muni, dist } = useMapGeo();
  const option = useMemo(() => (muni && dist ? buildMapOption(spec, muni, dist) : null), [spec, muni, dist]);
  if (!option) return <div className="mapbox skel" />;
  return (
    <div className="mapbox">
      <EChart option={option} label={'Карта на България: ' + spec.legendTitle} style={{ position: 'absolute', inset: 0 }}
        onEvents={{ click: (p) => p.seriesIndex === 0 && onSelect?.(p.name) }} />
      <SrTable caption={'Карта на България: ' + spec.legendTitle} header={[spec.level === 'm' ? 'Община' : 'Област', spec.legendTitle]}
        rows={Object.keys(spec.names).map((c) => [spec.names[c], spec.zero?.[c] ? 'без клубове' : SCALES[spec.scale].signed ? sgn(spec.values[c] ?? 0) : fmt(spec.values[c] ?? 0)])} />
    </div>
  );
}
