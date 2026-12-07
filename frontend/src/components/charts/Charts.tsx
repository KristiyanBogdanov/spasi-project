/**
 * Chart components. Marks follow one spec: 2 px lines, markers of 8 px with a surface ring, bars at
 * most 20 px thick with a rounded data end, recessive solid grid, no dual axes, no interpolation.
 * Single-series charts use series colour 1 for every mark (never colour by value or rank).
 */
import { forwardRef, useMemo } from "react";
import type { GapInterval, Series } from "../../api/types";
import { t } from "../../i18n/bg";
import { colors, seriesColor } from "../../lib/colors";
import { fmtInt, fmtLabel, fmtPeriod, fmtSigned } from "../../lib/format";
import {
  axisStyle,
  EChart,
  legendStyle,
  SYMBOLS,
  tooltipBox,
  tooltipStyle,
  type ChartOption,
  type EChartHandle,
} from "./EChart";

const DAY = 24 * 3600 * 1000;

function monthEnd(label: string): string {
  const [y, m] = label.split("-").map(Number);
  const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
  return `${label}-${String(last).padStart(2, "0")}`;
}

/** Diagonal hatch for "no versions" bands; falls back to the plain band colour where no canvas exists. */
let hatch: unknown;
function gapFill(): unknown {
  if (hatch !== undefined) return hatch;
  hatch = colors.gapBand;
  try {
    const canvas = document.createElement("canvas");
    canvas.width = 8;
    canvas.height = 8;
    const ctx = canvas.getContext("2d");
    if (ctx) {
      ctx.fillStyle = colors.gapBand;
      ctx.fillRect(0, 0, 8, 8);
      ctx.strokeStyle = colors.border;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(-2, 10);
      ctx.lineTo(10, -2);
      ctx.moveTo(-2, 2);
      ctx.lineTo(2, -2);
      ctx.moveTo(6, 10);
      ctx.lineTo(10, 6);
      ctx.stroke();
      hatch = { image: canvas, repeat: "repeat" };
    }
  } catch {
    /* jsdom: no canvas */
  }
  return hatch;
}

const gapArea = (from: string | number, to: string | number, name: string, label = true) => [
  {
    xAxis: from,
    name: label ? name : "",
    itemStyle: { color: gapFill() },
    label: { show: label, position: "insideTop", color: colors.textSecondary, fontSize: 11 },
  },
  { xAxis: to },
];

// ------------------------------------------------------------------------------------------------
interface HistoryProps {
  series: Series[];
  gapIntervals: GapInterval[];
  fillUntil?: string | null;
  selectedLabel?: string | null;
  unitShort: string;
  granularity?: "snapshot" | "year";
  height?: number;
  ariaLabel: string;
  compact?: boolean;
  /** Vertical marks on dates of documented changes (e.g. a change of the scope of a category). */
  marks?: { sortDate: string; label: string }[];
}

/** Observed states as points joined by lines; the line is broken wherever versions are missing. */
export const HistoryLineChart = forwardRef<EChartHandle, HistoryProps>(function HistoryLineChart(
  {
    series,
    gapIntervals,
    fillUntil,
    selectedLabel,
    unitShort,
    granularity = "snapshot",
    height = 320,
    ariaLabel,
    compact,
    marks,
  },
  ref,
) {
  const option = useMemo<ChartOption>(() => {
    const multi = series.length > 1;
    const base = {
      grid: { left: 8, right: compact ? 12 : 24, top: multi ? 44 : 16, bottom: 8, containLabel: true },
      legend: multi ? { ...legendStyle, top: 0, left: 0, type: "scroll" } : undefined,
      yAxis: {
        type: "value",
        min: 0,
        minInterval: 1,
        ...axisStyle,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { ...axisStyle.axisLabel, formatter: (v: number) => fmtInt(v) },
      },
    };
    const lineBase = (i: number) => ({
      type: "line" as const,
      symbol: SYMBOLS[i % SYMBOLS.length],
      symbolSize: compact ? 6 : 8,
      showSymbol: true,
      connectNulls: false,
      lineStyle: { width: 2, color: seriesColor(i), cap: "round" as const, join: "round" as const },
      itemStyle: { color: seriesColor(i), borderColor: colors.surface, borderWidth: compact ? 1 : 2 },
      emphasis: { focus: "none" as const, scale: 1.3 },
    });

    if (granularity === "year") {
      const periods = series[0]?.points.map((p) => p.period) ?? [];
      const empty = periods.filter((_, i) => series.every((s) => s.points[i]?.value === null));
      return {
        ...base,
        xAxis: { type: "category", data: periods, ...axisStyle, splitLine: { show: false } },
        tooltip: {
          trigger: "axis",
          ...tooltipStyle,
          axisPointer: { type: "line", lineStyle: { color: colors.axis } },
          formatter: (params: { dataIndex: number }[]) => {
            const i = params[0]?.dataIndex ?? 0;
            const first = series[0]?.points[i];
            const title = first?.label
              ? `${periods[i]} · ${t.common.version} ${fmtLabel(first.label)}`
              : `${periods[i]} · ${t.history.series.noObservation}`;
            return tooltipBox(
              title,
              series.map((s, k) => ({
                color: seriesColor(k),
                name: s.name || unitShort,
                value: fmtInt(s.points[i]?.value),
              })),
            );
          },
        },
        series: series.map((s, i) => ({
          ...lineBase(i),
          name: s.name || unitShort,
          data: s.points.map((p) => p.value),
          markArea:
            i === 0 && empty.length
              ? { silent: true, data: empty.map((p) => gapArea(p, p, t.history.series.gapBand)) }
              : undefined,
        })),
      };
    }

    const labelOf = new Map<string, string>();
    series.forEach((s) => s.points.forEach((p) => p.sort_date && p.label && labelOf.set(p.sort_date, p.label)));
    const firstDate = series[0]?.points[0]?.sort_date ?? null;
    // every gap is banded; only wide ones carry the text, so neighbouring labels never collide
    const areas: unknown[] = gapIntervals.map((g) =>
      gapArea(g.from_sort_date, g.to_sort_date, t.history.series.gapBand, g.days > 300 && !compact),
    );
    if (fillUntil && firstDate && firstDate <= monthEnd(fillUntil)) {
      areas.push([
        {
          xAxis: firstDate,
          name: t.history.series.fillBand,
          itemStyle: { color: colors.fillBand },
          label: { show: !compact, position: "insideTopLeft", color: colors.textSecondary, fontSize: 11 },
        },
        { xAxis: monthEnd(fillUntil) },
      ]);
    }
    const breaks = new Set(gapIntervals.map((g) => g.to_sort_date));
    return {
      ...base,
      xAxis: {
        type: "time",
        ...axisStyle,
        splitLine: { show: false },
        axisLabel: {
          ...axisStyle.axisLabel,
          hideOverlap: true,
          formatter: { year: "{yyyy}", month: "{MM}.{yyyy}", day: "{dd}.{MM}" },
        },
      },
      tooltip: {
        trigger: "axis",
        ...tooltipStyle,
        axisPointer: { type: "line", lineStyle: { color: colors.axis }, snap: true },
        formatter: (params: { value: [string, number | null]; seriesIndex: number }[]) => {
          const date = params.find((p) => p.value?.[1] !== null)?.value?.[0] ?? params[0]?.value?.[0];
          const label = labelOf.get(String(date).slice(0, 10));
          const rows = params
            .filter((p) => p.value?.[1] !== null && p.seriesIndex < series.length)
            .map((p) => ({
              color: seriesColor(p.seriesIndex),
              name: series[p.seriesIndex].name || unitShort,
              value: fmtInt(p.value[1]),
            }));
          return tooltipBox(`${t.common.version} ${fmtLabel(label)}`, rows);
        },
      },
      series: series.map((s, i) => {
        const data: [string, number | null][] = [];
        for (const p of s.points) {
          if (!p.sort_date) continue;
          if (breaks.has(p.sort_date) && data.length) {
            // a null between two observed points breaks the line across the gap (never interpolated)
            const prev = new Date(data[data.length - 1][0]).getTime();
            data.push([new Date((prev + new Date(p.sort_date).getTime()) / 2).toISOString().slice(0, 10), null]);
          }
          data.push([p.sort_date, p.value]);
        }
        const selected = selectedLabel ? s.points.find((p) => p.label === selectedLabel) : undefined;
        return {
          ...lineBase(i),
          name: s.name || unitShort,
          data,
          markArea: i === 0 && areas.length ? { silent: true, data: areas } : undefined,
          markLine:
            i === 0 && marks?.length
              ? {
                  silent: true,
                  symbol: "none",
                  lineStyle: { color: colors.selected, type: "solid", width: 1 },
                  label: {
                    color: colors.text,
                    fontSize: 11,
                    position: "insideEndTop",
                    formatter: (p: { name: string }) => p.name,
                  },
                  data: marks.map((m) => ({ xAxis: m.sortDate, name: m.label })),
                }
              : undefined,
          markPoint:
            selected && selected.sort_date
              ? {
                  silent: true,
                  symbol: "circle",
                  symbolSize: 16,
                  data: [{ coord: [selected.sort_date, selected.value], name: t.history.series.selected }],
                  itemStyle: { color: "transparent", borderColor: colors.selected, borderWidth: 2 },
                  label: { show: false },
                }
              : undefined,
        };
      }),
    };
  }, [series, gapIntervals, fillUntil, selectedLabel, unitShort, granularity, compact, marks]);
  return <EChart ref={ref} option={option} height={height} ariaLabel={ariaLabel} />;
});

// ------------------------------------------------------------------------------------------------
interface RankProps {
  rows: { id: string; name: string; value: number }[];
  unitShort: string;
  ariaLabel: string;
  onSelect?: (id: string) => void;
}

/** Horizontal ranked bars, one colour, the exact value at the tip of every bar. */
export const RankBarChart = forwardRef<EChartHandle, RankProps>(function RankBarChart(
  { rows, unitShort, ariaLabel, onSelect },
  ref,
) {
  const option = useMemo<ChartOption>(
    () => ({
      grid: { left: 8, right: 56, top: 8, bottom: 8, containLabel: true },
      xAxis: {
        type: "value",
        min: 0,
        minInterval: 1,
        ...axisStyle,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { ...axisStyle.axisLabel, formatter: (v: number) => fmtInt(v), hideOverlap: true },
      },
      yAxis: {
        type: "category",
        inverse: true,
        data: rows.map((r) => r.name),
        ...axisStyle,
        splitLine: { show: false },
        axisTick: { show: false },
        axisLabel: { ...axisStyle.axisLabel, color: colors.text, width: 170, overflow: "truncate" },
      },
      tooltip: {
        trigger: "item",
        ...tooltipStyle,
        formatter: (p: { dataIndex: number }) =>
          tooltipBox(rows[p.dataIndex].name, [
            { color: seriesColor(0), name: unitShort, value: fmtInt(rows[p.dataIndex].value) },
          ]),
      },
      series: [
        {
          type: "bar",
          data: rows.map((r) => r.value),
          barMaxWidth: 20,
          itemStyle: { color: seriesColor(0), borderRadius: [0, 4, 4, 0] },
          emphasis: { itemStyle: { color: colors.atlas[6] } },
          label: {
            show: true,
            position: "right",
            color: colors.text,
            fontSize: 12,
            formatter: (p: { value: number }) => fmtInt(p.value),
          },
          cursor: onSelect ? "pointer" : "default",
        },
      ],
    }),
    [rows, unitShort, onSelect],
  );
  return (
    <EChart
      ref={ref}
      option={option}
      height={Math.max(120, rows.length * 30 + 28)}
      ariaLabel={ariaLabel}
      onClick={(p) => p.dataIndex !== undefined && onSelect?.(rows[p.dataIndex].id)}
    />
  );
});

// ------------------------------------------------------------------------------------------------
interface GroupedProps {
  categories: string[];
  groups: { name: string; values: (number | null)[] }[];
  unitShort: string;
  ariaLabel: string;
}

/** Compared objects side by side; with two versions each object has one bar per version. */
export const GroupedBarChart = forwardRef<EChartHandle, GroupedProps>(function GroupedBarChart(
  { categories, groups, unitShort, ariaLabel },
  ref,
) {
  const option = useMemo<ChartOption>(
    () => ({
      grid: { left: 8, right: 56, top: groups.length > 1 ? 36 : 8, bottom: 8, containLabel: true },
      legend: groups.length > 1 ? { ...legendStyle, top: 0, left: 0 } : undefined,
      xAxis: {
        type: "value",
        min: 0,
        minInterval: 1,
        ...axisStyle,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { ...axisStyle.axisLabel, formatter: (v: number) => fmtInt(v), hideOverlap: true },
      },
      yAxis: {
        type: "category",
        inverse: true,
        data: categories,
        ...axisStyle,
        splitLine: { show: false },
        axisTick: { show: false },
        axisLabel: { ...axisStyle.axisLabel, color: colors.text, width: 170, overflow: "truncate" },
      },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow", shadowStyle: { color: colors.gapBand, opacity: 0.6 } },
        ...tooltipStyle,
        formatter: (params: { dataIndex: number }[]) => {
          const i = params[0]?.dataIndex ?? 0;
          return tooltipBox(
            categories[i],
            groups.map((g, k) => ({ color: seriesColor(k), name: g.name || unitShort, value: fmtInt(g.values[i]) })),
          );
        },
      },
      series: groups.map((g, k) => ({
        type: "bar",
        name: g.name || unitShort,
        data: g.values,
        barMaxWidth: 18,
        barGap: "12%",
        itemStyle: { color: seriesColor(k), borderRadius: [0, 4, 4, 0], borderColor: colors.surface, borderWidth: 1 },
        label: {
          show: true,
          position: "right",
          color: colors.text,
          fontSize: 12,
          formatter: (p: { value: number | null }) => fmtInt(p.value),
        },
      })),
    }),
    [categories, groups, unitShort],
  );
  return (
    <EChart
      ref={ref}
      option={option}
      height={Math.max(140, categories.length * (groups.length > 1 ? 54 : 34) + 56)}
      ariaLabel={ariaLabel}
    />
  );
});

// ------------------------------------------------------------------------------------------------
interface DivergingProps {
  rows: { key: string; label: string; up: number; down: number; gap: boolean }[];
  upName: string;
  downName: string;
  ariaLabel: string;
  gapName: string;
}

/** Appeared (above zero) and disappeared (below zero) per transition; direction is also in the sign and the legend. */
export const DivergingBarChart = forwardRef<EChartHandle, DivergingProps>(function DivergingBarChart(
  { rows, upName, downName, ariaLabel, gapName },
  ref,
) {
  const option = useMemo<ChartOption>(() => {
    const [, down, , up] = colors.diverging;
    // bands only: the meaning of the hatch is in the note, the tooltip and the table (labels would collide)
    const gaps = rows.filter((r) => r.gap).map((r) => gapArea(r.label, r.label, gapName, false));
    return {
      grid: { left: 8, right: 16, top: 40, bottom: 8, containLabel: true },
      legend: { ...legendStyle, top: 0, left: 0 },
      xAxis: {
        type: "category",
        data: rows.map((r) => r.label),
        ...axisStyle,
        splitLine: { show: false },
        axisLabel: { ...axisStyle.axisLabel, rotate: rows.length > 12 ? 60 : 0, hideOverlap: true },
      },
      yAxis: {
        type: "value",
        minInterval: 1,
        ...axisStyle,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { ...axisStyle.axisLabel, formatter: (v: number) => fmtSigned(v) },
      },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow", shadowStyle: { color: colors.gapBand, opacity: 0.6 } },
        ...tooltipStyle,
        formatter: (params: { dataIndex: number }[]) => {
          const r = rows[params[0]?.dataIndex ?? 0];
          return tooltipBox(
            r.key,
            [
              { color: up, name: upName, value: fmtSigned(r.up) },
              { color: down, name: downName, value: fmtSigned(-r.down) },
            ],
            r.gap ? gapName : undefined,
          );
        },
      },
      series: [
        {
          type: "bar",
          name: `+ ${upName}`,
          stack: "t",
          data: rows.map((r) => r.up),
          barMaxWidth: 20,
          itemStyle: { color: up, borderRadius: [4, 4, 0, 0] },
          markArea: gaps.length ? { silent: true, data: gaps } : undefined,
        },
        {
          type: "bar",
          name: `− ${downName}`,
          stack: "t",
          data: rows.map((r) => -r.down),
          barMaxWidth: 20,
          itemStyle: { color: down, borderRadius: [0, 0, 4, 4] },
        },
      ],
    };
  }, [rows, upName, downName, gapName]);
  return <EChart ref={ref} option={option} height={340} ariaLabel={ariaLabel} />;
});

// ------------------------------------------------------------------------------------------------
interface EventProps {
  points: { period: string; value: number; coverage: string; flags: string[] }[];
  unitShort: string;
  ariaLabel: string;
  fillUntil?: string | null;
}

/** Events as bars per period; partially observed periods, the initial fill and an incomplete year are banded. */
export const EventBarChart = forwardRef<EChartHandle, EventProps>(function EventBarChart(
  { points, unitShort, ariaLabel, fillUntil },
  ref,
) {
  const option = useMemo<ChartOption>(() => {
    const labels = points.map((p) => fmtPeriod(p.period));
    const areas: unknown[] = [];
    const run = (test: (p: EventProps["points"][number]) => boolean, make: (from: string, to: string) => unknown) => {
      let start = -1;
      points.forEach((p, i) => {
        const hit = test(p);
        if (hit && start < 0) start = i;
        if ((!hit || i === points.length - 1) && start >= 0) {
          areas.push(make(labels[start], labels[hit ? i : i - 1]));
          start = -1;
        }
      });
    };
    run(
      (p) => p.coverage === "partially_observed" || p.coverage === "before_first_snapshot",
      (a, b) => gapArea(a, b, t.history.events.bandPartial),
    );
    if (fillUntil) {
      run(
        (p) => p.flags.includes("initial_fill_period") && p.coverage === "covered_by_snapshots",
        (a, b) => [
          {
            xAxis: a,
            name: t.history.series.fillBand,
            itemStyle: { color: colors.fillBand },
            label: { show: true, position: "insideTop", color: colors.textSecondary, fontSize: 11 },
          },
          { xAxis: b },
        ],
      );
    }
    const incomplete = points.findIndex((p) => p.flags.includes("incomplete_current_year"));
    return {
      grid: { left: 8, right: 16, top: 28, bottom: 8, containLabel: true },
      xAxis: {
        type: "category",
        data: labels,
        ...axisStyle,
        splitLine: { show: false },
        axisLabel: { ...axisStyle.axisLabel, hideOverlap: true, rotate: points.length > 16 ? 60 : 0 },
      },
      yAxis: {
        type: "value",
        min: 0,
        minInterval: 1,
        ...axisStyle,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { ...axisStyle.axisLabel, formatter: (v: number) => fmtInt(v) },
      },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow", shadowStyle: { color: colors.gapBand, opacity: 0.6 } },
        ...tooltipStyle,
        formatter: (params: { dataIndex: number }[]) => {
          const p = points[params[0]?.dataIndex ?? 0];
          const notes = [t.history.events.coverage[p.coverage] ?? p.coverage];
          if (p.flags.includes("incomplete_current_year")) notes.push(t.history.events.bandIncomplete);
          return tooltipBox(
            fmtPeriod(p.period),
            [{ color: seriesColor(0), name: unitShort, value: fmtInt(p.value) }],
            notes.join(" · "),
          );
        },
      },
      series: [
        {
          type: "bar",
          data: points.map((p) => p.value),
          barMaxWidth: 20,
          itemStyle: { color: seriesColor(0), borderRadius: [4, 4, 0, 0] },
          markArea: areas.length ? { silent: true, data: areas } : undefined,
          markLine:
            incomplete >= 0
              ? {
                  silent: true,
                  symbol: "none",
                  lineStyle: { color: colors.axis, type: "solid", width: 1 },
                  label: {
                    formatter: t.history.events.bandIncomplete,
                    color: colors.textSecondary,
                    fontSize: 11,
                    position: "insideEndTop",
                  },
                  data: [{ xAxis: labels[incomplete] }],
                }
              : undefined,
        },
      ],
    };
  }, [points, unitShort, fillUntil]);
  return <EChart ref={ref} option={option} height={320} ariaLabel={ariaLabel} />;
});

export { DAY };
