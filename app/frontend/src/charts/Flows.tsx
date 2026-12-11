// Added / removed clubs between consecutive versions, under the Trends line on the same broken axis (spec §11.6.4).
import { useEffect, useMemo, useRef, useState } from 'react';
import type { VersionInfo } from '../api/client';
import { fmt, minusCount, plusCount, vlab } from '../lib/format';
import { asOfMs, axisBreaks, fillEndIndex } from '../lib/versions';
import { echarts, FONT, type EChartsOption } from './echarts';
import { TOOLTIP_BASE } from './EChart';
import { SrTable } from '../components/ui';
import { flowTable, tableStrings } from './timeTables';
import { breakGraphic } from './TrendLine';

const CAP = 200;
const UP = '#0d9488';
const DN = '#ea580c';

export interface FlowSpec {
  versions: VersionInfo[];
  added: (number | null)[];
  removed: (number | null)[];
  iv: number;
  ib: number;
  leftAxis: number;
  compact: boolean; // phone: 5 px columns, room threshold 34
  hi: number | null; // hovered version (others drop to 35 %)
}

/** viewBox width of the prototype (1152 desktop, 600 phone): the room threshold is measured in these units. */
const VB = { desktop: 1152, phone: 600 };

export function buildFlowOption(spec: FlowSpec, width: number): EChartsOption {
  const { versions, iv, ib } = spec;
  const ts = versions.map(asOfMs);
  const breaks = axisBreaks(versions);
  const fe = fillEndIndex(versions);
  const bw = spec.compact ? 5 : 7;
  const inWin = (i: number) => i > ib && i <= iv;
  // numbers inside the comparison window only when there is room (≥ 26 / 34 viewBox units between columns)
  const vb = spec.compact ? VB.phone : VB.desktop;
  const plotW = Math.max(1, width - spec.leftAxis - 18);
  // pixels per millisecond outside the breaks (each break takes 3.5 % of the plot width)
  const gapTime = breaks.reduce((acc, [a, b]) => acc + (ts[b] - ts[a]), 0);
  const pxPerMs = (plotW * (1 - 0.035 * breaks.length)) / Math.max(1, ts[ts.length - 1] - ts[0] - gapTime);
  const winIdx = versions.map((_, i) => i).filter((i) => i > 0 && inWin(i));
  let minGap = Infinity;
  for (let k = 1; k < winIdx.length; k += 1) {
    const a = winIdx[k - 1];
    const b = winIdx[k];
    const across = breaks.some(([x, y]) => x === a && y === b);
    minGap = Math.min(minGap, across ? plotW * 0.035 : (ts[b] - ts[a]) * pxPerMs);
  }
  const room = (minGap * vb) / width >= (spec.compact ? 34 : 26);
  const data = versions.map((_, i) => [ts[i], i]).filter(([, i]) => i > 0);
  const winFrom = Math.max(ib, 0);
  const areas: object[] = [];
  if (iv > winFrom) {
    let start = winFrom;
    for (const [a, b] of breaks) {
      if (a >= start && b <= iv) {
        if (a > start) areas.push([{ xAxis: ts[start], itemStyle: { color: 'rgba(29,78,216,0.07)' } }, { xAxis: ts[a] }]);
        start = b;
      }
    }
    if (iv > start) areas.push([{ xAxis: ts[start], itemStyle: { color: 'rgba(29,78,216,0.07)' } }, { xAxis: ts[iv] }]);
  }
  return {
    animation: false,
    aria: { enabled: true, label: { description: 'Вписани и отпаднали клубове между версиите' } },
    grid: { left: spec.leftAxis, right: 18, top: 14, bottom: 14 },
    xAxis: {
      type: 'time', min: ts[0], max: ts[ts.length - 1], breaks: breaks.map(([a, b]) => ({ start: ts[a], end: ts[b], gap: '3.5%' })),
      breakArea: { show: false, expandOnClick: false }, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { show: false }, splitLine: { show: false },
    },
    yAxis: { type: 'value', min: -1, max: 1, show: false },
    tooltip: {
      ...TOOLTIP_BASE, trigger: 'item', confine: true,
      formatter: (p: { data: number[] }) => {
        const i = p.data[1];
        const after = breaks.find(([, b]) => b === i);
        return `${vlab(versions[i].label)}: ${plusCount(spec.added[i] ?? 0)} вписани, ${minusCount(spec.removed[i] ?? 0)} отпаднали` +
          (after ? ` (за целия период ${vlab(versions[after[0]].label)} – ${vlab(versions[after[1]].label)})` : '');
      },
    },
    series: [
      {
        type: 'line', data: [], markArea: areas.length ? { silent: true, data: areas } : undefined, silent: true,
      },
      {
        type: 'line', data: [[ts[0], 0], [ts[ts.length - 1], 0]], silent: true, symbol: 'none', lineStyle: { color: '#9aa1ad', width: 1 }, z: 1,
      },
      {
        type: 'custom', data, z: 5,
        renderItem: (_params: unknown, api: { value: (d: number) => number; coord: (v: number[]) => number[] }) => {
          const i = api.value(1);
          const t = api.value(0);
          const [x, mid] = api.coord([t, 0]);
          const top = api.coord([t, 1])[1];
          const half = mid - top;
          const nw = spec.added[i] ?? 0;
          const rm = spec.removed[i] ?? 0;
          const hu = (Math.min(nw, CAP) / CAP) * half;
          const hd = (Math.min(rm, CAP) / CAP) * half;
          const op = spec.hi === null || spec.hi === i ? 1 : 0.35;
          const capU = nw > CAP;
          const capD = rm > CAP;
          const after = i > fe;
          const children: object[] = [
            { type: 'rect', shape: { x: x - bw / 2, y: mid - hu, width: bw, height: hu, r: 1.5 }, style: { fill: UP, opacity: op } },
            { type: 'rect', shape: { x: x - bw / 2, y: mid, width: bw, height: hd, r: 1.5 }, style: { fill: DN, opacity: op } },
          ];
          if (capU) children.push({ type: 'rect', shape: { x: x - bw / 2, y: mid - half + 6, width: bw, height: 2.5 }, style: { fill: '#ffffff', opacity: op } });
          if (capD) children.push({ type: 'rect', shape: { x: x - bw / 2, y: mid + half - 8, width: bw, height: 2.5 }, style: { fill: '#ffffff', opacity: op } });
          const label = (text: string, y: number, color: string, above: boolean, size: number) =>
            children.push({ type: 'text', silent: true, style: { text, x, y, fill: color, font: `600 ${size}px ${FONT}`, textAlign: 'center', textVerticalAlign: above ? 'bottom' : 'top', opacity: op } });
          if (after && capU) label('+' + fmt(nw), mid - half - 1, '#0f766e', true, 11.5);
          if (after && capD) label('−' + fmt(rm), mid + half + 1, '#c2410c', false, 11.5);
          if (room && inWin(i)) {
            if (nw && !(capU && after)) label('+' + fmt(nw), mid - hu - 2, '#0f766e', true, 11);
            if (rm && !(capD && after)) label('−' + fmt(rm), mid + hd + 2, '#c2410c', false, 11);
          }
          return { type: 'group', children };
        },
      },
    ],
  };
}

type Chart = ReturnType<typeof echarts.init>;

export function FlowsChart({ spec, aspect }: { spec: FlowSpec; aspect: [number, number] }) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<Chart | null>(null);
  const [width, setWidth] = useState(0);
  const option = useMemo(() => (width ? buildFlowOption(spec, width) : null), [spec, width]);
  useEffect(() => {
    if (!ref.current) return;
    const c = echarts.init(ref.current, null, { renderer: 'canvas' });
    chart.current = c;
    const ro = new ResizeObserver(() => {
      c.resize();
      setWidth(ref.current?.clientWidth ?? 0);
    });
    ro.observe(ref.current);
    setWidth(ref.current.clientWidth);
    return () => {
      ro.disconnect();
      c.dispose();
    };
  }, []);
  useEffect(() => {
    const c = chart.current;
    if (option && c) {
      c.setOption(option, { notMerge: true });
      c.setOption({ graphic: flowBreakGraphic(c, spec.versions) });
    }
  }, [option]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <div ref={ref} role="img" aria-label="Вписани и отпаднали клубове между версиите" style={{ width: '100%', aspectRatio: `${aspect[0]} / ${aspect[1]}` }} />
      {(() => {
        const t = flowTable(spec.versions, spec.added, spec.removed);
        return <SrTable caption="Вписани и отпаднали клубове между версиите" header={t.header} rows={tableStrings(t)} />;
      })()}
    </>
  );
}

/** White gap over the break (as in the prototype), no marks. */
export function flowBreakGraphic(chart: Chart, versions: VersionInfo[]): object[] {
  const ts = versions.map(asOfMs);
  return axisBreaks(versions).map(([a, b]) => {
    const x0 = (chart.convertToPixel({ xAxisIndex: 0 }, ts[a]) as number) + 3;
    const x1 = (chart.convertToPixel({ xAxisIndex: 0 }, ts[b]) as number) - 3;
    return { type: 'rect', z: 4, silent: true, shape: { x: x0, y: 0, width: Math.max(0, x1 - x0), height: 400 }, style: { fill: '#ffffff' } };
  });
}

export function FlowLegend({ sumLabel, added, removed }: { sumLabel: string; added: number; removed: number }) {
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: '6px 16px', fontSize: 12.5, color: '#4b5260', paddingTop: 8 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 14px' }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 10, height: 10, borderRadius: 2, background: UP }} />вписани</span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 10, height: 10, borderRadius: 2, background: DN }} />отпаднали</span>
        <span style={{ color: '#6b7280' }}>спрямо предходната версия</span>
      </div>
      <span>
        {sumLabel}
        <span style={{ fontWeight: 600, color: added ? '#0f766e' : '#5b6270' }}>{plusCount(added)}</span> / <span style={{ fontWeight: 600, color: removed ? '#c2410c' : '#5b6270' }}>{minusCount(removed)}</span>
      </span>
    </div>
  );
}

export { breakGraphic };
