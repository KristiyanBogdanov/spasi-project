// Line of clubs per registry version on a time axis with breaks (spec §11.6.3, prototype lineChart()).
import { useEffect, useMemo, useRef, useState } from 'react';
import type { VersionInfo } from '../api/client';
import { clubsWord, fmt, minusCount, plusCount, sgn, vlab } from '../lib/format';
import { asOfMs, axisBreaks, fillEndIndex } from '../lib/versions';
import { echarts, FONT, type EChartsOption } from './echarts';
import { TOOLTIP_BASE } from './EChart';
import { MARK_GAP, MARK_OVERHANG, markLabelWidth, placeLabel, type Box } from './markPlacement';
import { SrTable } from '../components/ui';
import { tableStrings, trendTable } from './timeTables';

export interface TrendSeries { name: string; color: string; values: number[] } // one value per version (all versions)

export interface TrendSpec {
  versions: VersionInfo[];
  series: TrendSeries[];
  iv: number;
  ib: number;
  from: number; // first version index shown (profiles: 01.2021)
  zoom: boolean; // fitted y-axis (profiles) or 0..niceMax (Trends)
  marks: boolean; // b and v marks (single-series charts)
  window: boolean; // comparison window band
  fillBand: boolean; // initial filling band (Trends only)
  compact: boolean; // phone variant or small multiples: r 2.6, every second y tick
  leftAxis: number; // px reserved for y labels (56 / 44 / 48)
  flowsFoot?: { added: (number | null)[]; removed: (number | null)[] }; // Trends tooltip footer
  ariaLabel: string;
}

const GAP = '3.5%';
const INK = '#14171f';

export function niceMax(x: number): number {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(1, x))));
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= x) return m * p;
  return 10 * p;
}

export function niceStep(x: number): number {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(1e-9, x))));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= x) return m * p;
  return 10 * p;
}

/** y range: Trends 0..niceMax with 4 intervals; profiles fitted (spec §11.6.3). */
export function yRange(values: number[], zoom: boolean): { y0: number; y1: number; step: number } {
  if (!values.length) return { y0: 0, y1: 4, step: 1 };
  if (!zoom) {
    const y1 = niceMax(Math.max(1, ...values));
    return { y0: 0, y1, step: y1 / 4 };
  }
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const step = niceStep(Math.max(2, hi - lo) / 4);
  const y0 = Math.max(0, Math.floor((lo - step / 4) / step) * step);
  let y1 = Math.ceil((hi + step / 4) / step) * step;
  if (y1 - y0 < step * 2) y1 = y0 + step * 2;
  return { y0, y1, step };
}

/** Year labels at 1 January; a year inside a break is placed at the first version after it; collisions dropped. */
export function yearTicks(versions: VersionInfo[], from: number, compact: boolean): number[] {
  const ts = versions.map(asOfMs);
  const breaks = axisBreaks(versions);
  const first = ts[from];
  const last = ts[ts.length - 1];
  const out: number[] = [];
  const y0 = new Date(first).getUTCFullYear();
  const y1 = new Date(last).getUTCFullYear();
  for (let y = y0 + (Date.UTC(y0, 0, 1) < first ? 1 : 0); y <= y1; y += 1) {
    let ms = Date.UTC(y, 0, 1);
    const inBreak = breaks.find(([a, b]) => ms > ts[a] && ms < ts[b]);
    if (inBreak) {
      if (new Date(ts[inBreak[1]]).getUTCFullYear() !== y) continue;
      ms = ts[inBreak[1]];
    }
    if (compact && from === 0 && y % 2 === 1 && y !== 2025) continue;
    out.push(ms);
  }
  if (from > 0 && (out.length === 0 || out[0] > first) && new Date(first).getUTCMonth() === 0) out.unshift(first);
  return out;
}

/** Position of a time on the axis as a fraction of the plot width; each break takes 3.5 % (ECharts gap). */
export function axisFraction(versions: VersionInfo[], from: number): (t: number) => number {
  const ts = versions.map(asOfMs);
  const brs = axisBreaks(versions).filter(([a]) => a >= from);
  const t0 = ts[from];
  const gapTime = brs.reduce((acc, [a, b]) => acc + (ts[b] - ts[a]), 0);
  const scale = (1 - 0.035 * brs.length) / Math.max(1, ts[ts.length - 1] - t0 - gapTime);
  return (t: number) => {
    let f = 0;
    let prev = t0;
    for (const [a, b] of brs) {
      if (t <= ts[a]) break;
      if (t < ts[b]) return f + (ts[a] - prev) * scale + 0.035 * ((t - ts[a]) / (ts[b] - ts[a]));
      f += (ts[a] - prev) * scale + 0.035;
      prev = ts[b];
    }
    return f + (t - prev) * scale;
  };
}

function plotData(spec: TrendSpec, s: TrendSeries): (number | string)[][] {
  const ts = spec.versions.map(asOfMs);
  const breaks = axisBreaks(spec.versions);
  const out: (number | string)[][] = [];
  for (let i = spec.from; i < ts.length; i += 1) {
    out.push([ts[i], s.values[i], i]);
    // the line is not connected across a break: a gap point between the two versions
    const br = breaks.find(([a]) => a === i);
    if (br && br[1] < ts.length) out.push([(ts[br[0]] + ts[br[1]]) / 2, '-', -1]);
  }
  return out;
}

export function buildTrendOption(spec: TrendSpec, width: number, height: number): EChartsOption {
  const { versions, iv, ib, from } = spec;
  const ts = versions.map(asOfMs);
  const breaks = axisBreaks(versions).filter(([a]) => a >= from);
  const shown = spec.series.flatMap((s) => s.values.slice(from));
  const range = yRange(shown, spec.zoom);
  const { y0, step } = range;
  let { y1 } = range;
  const grid = { left: spec.leftAxis, right: width - 18, top: 10, bottom: height - 34 };
  const LABEL_H = 18;
  // headroom: a label above the maximum point must fit inside the plot (at most one extra tick step)
  if (spec.marks && spec.series.length === 1 && shown.length) {
    const yPx = (val: number, top: number) => grid.top + (1 - (val - y0) / (top - y0)) * (grid.bottom - grid.top);
    if (yPx(Math.max(...shown), y1) - grid.top < LABEL_H + MARK_GAP) y1 += step;
  }
  const r = spec.compact ? 2.6 : 3.2;
  const ticks: number[] = [];
  for (let t = y0; t <= y1 + 1e-9; t += step) ticks.push(t);
  const showTick = (val: number) => {
    const k = Math.round((val - y0) / step);
    return !spec.compact || ticks.length <= 4 || k % 2 === 0;
  };
  const years = yearTicks(versions, from, spec.compact);
  const xf = axisFraction(versions, from);
  // drop a year label that would collide with its neighbour (prototype: 6 % of the width, 12 % on phones)
  const minGap = (spec.compact ? 0.12 : 0.06) * width;
  const plotW = Math.max(1, width - spec.leftAxis - 18);
  const keptYears = years.filter((t, k) => k === years.length - 1 || (xf(years[k + 1]) - xf(t)) * plotW >= minGap);
  const winFrom = Math.max(ib, from);
  const fe = fillEndIndex(versions);
  const markAreas: object[] = [];
  if (spec.fillBand && from <= fe && fe > 0) {
    markAreas.push([
      { xAxis: ts[from], itemStyle: { color: '#f4f5f7' }, label: { show: true, position: spec.compact ? 'insideBottomRight' : 'insideTopLeft', formatter: spec.compact ? 'Попълване' : 'Начално попълване', color: '#5b6270', fontSize: 12, fontFamily: FONT, offset: spec.compact ? [-2, -6] : [2, 0] } },
      { xAxis: ts[fe] },
    ]);
  }
  if (spec.window && iv > winFrom) {
    // the band is interrupted where the axis breaks (the break itself stays white, as in the design)
    let start = winFrom;
    for (const [a, b] of breaks) {
      if (a >= start && b <= iv) {
        if (a > start) markAreas.push([{ xAxis: ts[start], itemStyle: { color: 'rgba(29,78,216,0.07)' } }, { xAxis: ts[a] }]);
        start = b;
      }
    }
    if (iv > start) markAreas.push([{ xAxis: ts[start], itemStyle: { color: 'rgba(29,78,216,0.07)' } }, { xAxis: ts[iv] }]);
  }
  const single = spec.series.length === 1 ? spec.series[0] : null;
  const markData: object[] = [];
  if (spec.marks && single) {
    const idx = [ib, iv].filter((i, k, a) => a.indexOf(i) === k && i >= from);
    const px = (i: number): [number, number] => [grid.left + xf(ts[i]) * (grid.right - grid.left),
      grid.top + (1 - (single.values[i] - y0) / (y1 - y0)) * (grid.bottom - grid.top)];
    // the line as pixel polylines (split at breaks) for the overlap test
    const lines: [number, number][][] = [[]];
    for (let i = from; i < ts.length; i += 1) {
      lines[lines.length - 1].push(px(i));
      if (breaks.some(([a]) => a === i)) lines.push([]);
    }
    const placed: Box[] = [];
    // v first (preferred above), then b (preferred below, as in the prototype) avoiding v's label
    for (const i of [...idx].sort((p, q) => (p === iv ? -1 : q === iv ? 1 : 0))) {
      const isV = i === iv;
      const num = fmt(single.values[i]);
      const rest = '· ' + vlab(versions[i].label);
      const [x, y] = px(i);
      const pl = placeLabel({ x, y }, { w: markLabelWidth(num, rest, FONT), h: LABEL_H }, grid, isV ? 'above' : 'below', lines, placed);
      placed.push(pl.box);
      markData.push({
        coord: [ts[i], single.values[i]],
        symbol: 'circle', symbolSize: 12, itemStyle: { color: '#ffffff', borderColor: INK, borderWidth: 2 },
        label: {
          show: true, formatter: `{n|${num}} {m|${rest}}`,
          position: pl.side === 'above' ? 'top' : 'bottom', align: pl.align, distance: MARK_GAP - 6,
          // extra vertical shift when the box had to move away from the line / the other label
          offset: [pl.align === 'right' ? MARK_OVERHANG : pl.align === 'left' ? -MARK_OVERHANG : 0,
            pl.side === 'above' ? pl.box.y1 - (y - MARK_GAP) : pl.box.y0 - (y + MARK_GAP)],
          rich: { n: { fontWeight: 700, color: INK, fontSize: 13, fontFamily: FONT, lineHeight: LABEL_H }, m: { color: '#5b6270', fontSize: 13, fontFamily: FONT, lineHeight: LABEL_H } },
        },
      });
    }
  }
  const series = spec.series.map((s, k) => ({
    type: 'line', name: s.name, data: plotData(spec, s), connectNulls: false, showAllSymbol: true, symbol: 'circle', symbolSize: r * 2,
    lineStyle: { width: 2, color: s.color, join: 'round', cap: 'round' }, itemStyle: { color: s.color, borderColor: '#ffffff', borderWidth: 1.5 },
    emphasis: { scale: 5.5 / r, itemStyle: { borderWidth: 2 }, lineStyle: { width: 2 } }, z: 3,
    markArea: k === 0 && markAreas.length ? { silent: true, data: markAreas } : undefined,
    markPoint: k === 0 && markData.length ? { silent: true, data: markData, z: 5 } : undefined,
    animation: false,
  }));
  return {
    animation: false,
    aria: { enabled: true, label: { description: spec.ariaLabel } },
    textStyle: { fontFamily: FONT },
    grid: { left: spec.leftAxis, right: 18, top: 10, bottom: 34, containLabel: false },
    xAxis: {
      type: 'time', min: ts[from], max: ts[ts.length - 1],
      breaks: breaks.map(([a, b]) => ({ start: ts[a], end: ts[b], gap: GAP })),
      breakArea: { show: false, expandOnClick: false },
      axisLine: { show: true, lineStyle: { color: '#9aa1ad', width: 1 } }, axisTick: { show: false }, splitLine: { show: false },
      axisLabel: { customValues: keptYears, formatter: (val: number) => String(new Date(val).getUTCFullYear()), color: '#5b6270', fontSize: 12, fontFamily: FONT, hideOverlap: false, margin: 10 },
      axisPointer: { show: true, type: 'line', snap: true, lineStyle: { color: INK, width: 1, type: [3, 3] }, label: { show: false } },
    },
    yAxis: {
      type: 'value', min: y0, max: y1, interval: step,
      axisLine: { show: false }, axisTick: { show: false },
      splitLine: { lineStyle: { color: '#eceef2', width: 1 } },
      axisLabel: { color: '#5b6270', fontSize: 12, fontFamily: FONT, formatter: (val: number) => (showTick(val) ? fmt(Math.round(val)) : ''), margin: 12 },
    },
    tooltip: {
      ...TOOLTIP_BASE, trigger: 'axis', confine: true, axisPointer: { type: 'line', lineStyle: { color: INK, type: [3, 3] } },
      formatter: (params: { data: (number | string)[]; seriesIndex: number }[]) => {
        const p = params.find((x) => typeof x.data?.[2] === 'number' && (x.data[2] as number) >= 0);
        if (!p) return '';
        const i = p.data[2] as number;
        const rows = spec.series.map((s) => {
          const val = s.values[i];
          const d = i > 0 ? val - s.values[i - 1] : null;
          const dc = d === null ? '' : d > 0 ? '#5eead4' : d < 0 ? '#fdba74' : '#d5d9e1';
          const name = spec.series.length > 1 ? s.name + ': ' : '';
          return `<div>${name}${fmt(val)} ${clubsWord(val)} ${d === null ? '' : `<span style="color:${dc};font-weight:600">${sgn(d)}</span>`}</div>`;
        });
        let foot: string;
        if (spec.flowsFoot) {
          const a = spec.flowsFoot.added[i] ?? 0;
          const rm = spec.flowsFoot.removed[i] ?? 0;
          foot = plusCount(a) + ' вписани · ' + minusCount(rm) + ' отпаднали';
        } else foot = i > 0 ? 'изменение спрямо ' + vlab(versions[i - 1].label) : 'първа публикувана версия';
        return `<div style="font-weight:600">${vlab(versions[i].label)}</div>${rows.join('')}<div style="color:#d5d9e1">${foot}</div>`;
      },
    },
    series,
  };
}

type Chart = ReturnType<typeof echarts.init>;

/** The break as in the prototype: a white gap (inset 3 px) over grid lines and baseline, two slanted marks on the baseline. */
export function breakGraphic(chart: Chart, versions: VersionInfo[], from: number): object[] {
  const ts = versions.map(asOfMs);
  const base = chart.convertToPixel({ yAxisIndex: 0 }, (chart.getOption() as { yAxis: { min: number }[] }).yAxis[0].min) as number;
  const top = 10;
  const out: object[] = [];
  for (const [a, b] of axisBreaks(versions).filter(([x]) => x >= from)) {
    const x0 = (chart.convertToPixel({ xAxisIndex: 0 }, ts[a]) as number) + 3;
    const x1 = (chart.convertToPixel({ xAxisIndex: 0 }, ts[b]) as number) - 3;
    if (!(x1 > x0)) continue;
    out.push({ type: 'rect', z: 1, silent: true, shape: { x: x0, y: top - 10, width: x1 - x0, height: base - top + 12 }, style: { fill: '#ffffff' } });
    for (const x of [x0, x1]) out.push({ type: 'line', z: 1, silent: true, shape: { x1: x - 3, y1: base + 5, x2: x + 3, y2: base - 5 }, style: { stroke: '#9aa1ad', lineWidth: 1.4 } });
  }
  return out;
}

/** Live chart; ``group`` connects small multiples for a shared hover. */
export function TrendChart({ spec, aspect, group, onHover }: { spec: TrendSpec; aspect: [number, number]; group?: string; onHover?: (i: number | null) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<Chart | null>(null);
  const [width, setWidth] = useState(0);
  const [breakTip, setBreakTip] = useState<{ x: number; y: number; text: string } | null>(null);
  const option = useMemo(() => (width ? buildTrendOption(spec, width, (width * aspect[1]) / aspect[0]) : null), [spec, width, aspect]);
  const kb = useRef(-1);
  const hoverCb = useRef(onHover);
  hoverCb.current = onHover;
  useEffect(() => {
    if (!ref.current) return;
    const c = echarts.init(ref.current, null, { renderer: 'canvas' });
    chart.current = c;
    if (group) {
      c.group = group;
      echarts.connect(group);
    }
    const ro = new ResizeObserver(() => {
      c.resize();
      setWidth(ref.current?.clientWidth ?? 0);
    });
    ro.observe(ref.current);
    setWidth(ref.current.clientWidth);
    return () => {
      ro.disconnect();
      c.dispose();
      chart.current = null;
    };
  }, [group]);
  useEffect(() => {
    const c = chart.current;
    if (option && c) {
      c.setOption(option, { notMerge: true });
      c.setOption({ graphic: breakGraphic(c, spec.versions, spec.from) });
    }
  }, [option]); // eslint-disable-line react-hooks/exhaustive-deps
  // tooltip over a break: „Няма публикувани версии между …“
  useEffect(() => {
    const c = chart.current;
    if (!c) return;
    const zr = c.getZr();
    const ts = spec.versions.map(asOfMs);
    const brs = axisBreaks(spec.versions).filter(([a]) => a >= spec.from);
    const onMove = (e: { offsetX: number; offsetY: number }) => {
      for (const [a, b] of brs) {
        const x0 = c.convertToPixel({ xAxisIndex: 0 }, ts[a]) as number;
        const x1 = c.convertToPixel({ xAxisIndex: 0 }, ts[b]) as number;
        if (e.offsetX > x0 + 3 && e.offsetX < x1 - 3) {
          c.dispatchAction({ type: 'hideTip' });
          setBreakTip({ x: e.offsetX, y: e.offsetY, text: `Няма публикувани версии между ${vlab(spec.versions[a].label)} и ${vlab(spec.versions[b].label)}` });
          return;
        }
      }
      setBreakTip(null);
    };
    const onOut = () => {
      setBreakTip(null);
      hoverCb.current?.(null);
    };
    const onPointer = (e: { axesInfo?: { value: number }[] }) => {
      const val = e.axesInfo?.[0]?.value;
      if (val === undefined || !hoverCb.current) return;
      let best = -1;
      let dist = Infinity;
      ts.forEach((t, i) => {
        if (i >= spec.from && Math.abs(t - val) < dist) {
          dist = Math.abs(t - val);
          best = i;
        }
      });
      hoverCb.current(best >= 0 ? best : null);
    };
    c.on('updateAxisPointer', onPointer as never);
    zr.on('mousemove', onMove);
    zr.on('globalout', onOut);
    return () => {
      c.off('updateAxisPointer', onPointer as never);
      zr.off('mousemove', onMove);
      zr.off('globalout', onOut);
    };
  }, [spec, option]);
  // keyboard: focus shows the tooltip at v; arrows move between versions (spec §11.6: tooltip on focus)
  const showAt = (i: number) => {
    const c = chart.current;
    if (!c) return;
    const data = plotData(spec, spec.series[0]);
    const di = data.findIndex((d) => d[2] === i);
    if (di >= 0) c.dispatchAction({ type: 'showTip', seriesIndex: 0, dataIndex: di });
  };
  return (
    <div style={{ position: 'relative' }}>
      <div ref={ref} role="img" aria-label={spec.ariaLabel} tabIndex={0} style={{ width: '100%', aspectRatio: `${aspect[0]} / ${aspect[1]}` }}
        onFocus={() => { kb.current = spec.iv; showAt(spec.iv); }}
        onBlur={() => chart.current?.dispatchAction({ type: 'hideTip' })}
        onKeyDown={(e) => {
          if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
            e.preventDefault();
            kb.current = Math.max(spec.from, Math.min(spec.versions.length - 1, kb.current + (e.key === 'ArrowLeft' ? -1 : 1)));
            showAt(kb.current);
          } else if (e.key === 'Escape') chart.current?.dispatchAction({ type: 'hideTip' });
        }} />
      {(() => {
        const t = trendTable(spec.versions, spec.series, spec.from);
        return <SrTable caption={spec.ariaLabel} header={t.header} rows={tableStrings(t)} />;
      })()}
      {breakTip && (
        <div className="dtip" role="status" style={{ position: 'absolute', left: breakTip.x + 14, top: breakTip.y, transform: 'translateY(-50%)', pointerEvents: 'none', zIndex: 3 }}>
          {breakTip.text}
        </div>
      )}
    </div>
  );
}

export function useIsPhone(): boolean {
  const q = '(max-width: 640px)';
  const [m, setM] = useState(() => typeof window !== 'undefined' && window.matchMedia(q).matches);
  useEffect(() => {
    const mq = window.matchMedia(q);
    const on = () => setM(mq.matches);
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, []);
  return m;
}
