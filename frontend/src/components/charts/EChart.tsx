/**
 * One shared wrapper around Apache ECharts (SVG renderer): size, base style, accessible name and
 * export of the rendered SVG. Only the chart types that are used are registered.
 */
import { BarChart, LineChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import type { EChartsCoreOption } from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import { usePrefersReducedMotion } from "../../lib/a11y";
import { colors } from "../../lib/colors";
import { embeddable } from "../../lib/svgExport";

echarts.use([
  LineChart,
  BarChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  SVGRenderer,
]);

export type ChartOption = EChartsCoreOption;

export interface EChartHandle {
  /** The chart as currently rendered, ready to be nested into an export document. */
  figure: () => { inner: string; width: number; height: number } | null;
}

export const FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif";
export const SYMBOLS = ["circle", "rect", "triangle", "diamond", "roundRect"] as const;

/** Recessive axes and grid; text always in the text colours, never in a series colour. */
export const axisStyle = {
  axisLine: { lineStyle: { color: colors.axis } },
  axisTick: { lineStyle: { color: colors.axis } },
  axisLabel: { color: colors.textSecondary, fontSize: 12 },
  splitLine: { lineStyle: { color: colors.grid, type: "solid" as const, width: 1 } },
  nameTextStyle: { color: colors.textSecondary },
};

export const legendStyle = {
  textStyle: { color: colors.textSecondary, fontSize: 12 },
  itemWidth: 18,
  itemHeight: 10,
  icon: undefined,
};

/** Tooltip content is built as DOM nodes with textContent - names from the data are never parsed as HTML. */
export function tooltipBox(
  title: string,
  rows: { color?: string; name: string; value: string }[],
  footer?: string,
): HTMLElement {
  const box = document.createElement("div");
  box.style.cssText = `font: 13px ${FONT}; color: ${colors.text}; min-width: 140px;`;
  const head = document.createElement("div");
  head.textContent = title;
  head.style.cssText = `color: ${colors.textSecondary}; margin-bottom: 4px;`;
  box.appendChild(head);
  for (const r of rows) {
    const line = document.createElement("div");
    line.style.cssText = "display: flex; align-items: center; gap: 6px; justify-content: space-between;";
    const left = document.createElement("span");
    left.style.cssText = "display: inline-flex; align-items: center; gap: 6px;";
    if (r.color) {
      const key = document.createElement("span");
      key.style.cssText = `display: inline-block; width: 12px; height: 3px; background: ${r.color};`;
      left.appendChild(key);
    }
    const name = document.createElement("span");
    name.textContent = r.name;
    name.style.color = colors.textSecondary;
    left.appendChild(name);
    const value = document.createElement("strong");
    value.textContent = r.value;
    line.appendChild(left);
    line.appendChild(value);
    box.appendChild(line);
  }
  if (footer) {
    const foot = document.createElement("div");
    foot.textContent = footer;
    foot.style.cssText = `color: ${colors.textSecondary}; margin-top: 4px; font-size: 12px; max-width: 260px; white-space: normal;`;
    box.appendChild(foot);
  }
  return box;
}

export const tooltipStyle = {
  backgroundColor: colors.surface,
  borderColor: colors.border,
  borderWidth: 1,
  padding: 8,
  textStyle: { color: colors.text, fontFamily: FONT },
  confine: true,
  appendToBody: false,
};

interface Props {
  option: ChartOption;
  height: number;
  ariaLabel: string;
  onClick?: (params: { name?: string; dataIndex?: number; seriesIndex?: number }) => void;
}

export const EChart = forwardRef<EChartHandle, Props>(function EChart({ option, height, ariaLabel, onClick }, ref) {
  const el = useRef<HTMLDivElement | null>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  const reduced = usePrefersReducedMotion();
  const click = useRef(onClick);
  click.current = onClick;

  useEffect(() => {
    if (!el.current) return;
    const instance = echarts.init(el.current, undefined, { renderer: "svg" });
    chart.current = instance;
    instance.on("click", (p) => click.current?.(p as { name?: string; dataIndex?: number; seriesIndex?: number }));
    const observer = new ResizeObserver(() => {
      if (el.current && el.current.clientWidth > 0) instance.resize();
    });
    observer.observe(el.current);
    return () => {
      observer.disconnect();
      instance.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    chart.current?.setOption(
      {
        animation: !reduced,
        animationDuration: 250,
        animationDurationUpdate: 200,
        textStyle: { fontFamily: FONT, color: colors.textSecondary },
        ...option,
      },
      { notMerge: true },
    );
  }, [option, reduced]);

  useImperativeHandle(
    ref,
    () => ({
      figure: () => {
        const instance = chart.current;
        if (!instance || instance.getWidth() <= 0) return null;
        const width = instance.getWidth();
        const h = instance.getHeight();
        return { inner: embeddable(instance.renderToSVGString(), width, h), width, height: h };
      },
    }),
    [],
  );

  return <div ref={el} role="img" aria-label={ariaLabel} style={{ width: "100%", height }} data-testid="echart" />;
});
