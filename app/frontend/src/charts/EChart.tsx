import { useEffect, useRef, type CSSProperties } from 'react';
import { echarts, type EChartsOption } from './echarts';

type Chart = ReturnType<typeof echarts.init>;

/** ECharts container: init once, setOption on change, resize with the container, dispose on unmount. */
export function EChart({ option, style, className, label, onReady, onEvents, tabIndex, onKeyDown }: {
  option: EChartsOption;
  style?: CSSProperties;
  className?: string;
  label: string;
  onReady?: (chart: Chart) => void;
  onEvents?: Record<string, (params: any) => void>; // eslint-disable-line @typescript-eslint/no-explicit-any
  tabIndex?: number;
  onKeyDown?: (e: React.KeyboardEvent, chart: Chart | null) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<Chart | null>(null);
  const events = useRef(onEvents);
  events.current = onEvents;
  useEffect(() => {
    if (!ref.current) return;
    const c = echarts.init(ref.current, null, { renderer: 'canvas' });
    chart.current = c;
    const names = ['click', 'mouseover', 'mouseout', 'globalout', 'updateAxisPointer', 'showTip', 'hideTip'];
    for (const n of names) c.on(n, (p: unknown) => events.current?.[n]?.(p));
    const ro = new ResizeObserver(() => c.resize());
    ro.observe(ref.current);
    onReady?.(c);
    return () => {
      ro.disconnect();
      c.dispose();
      chart.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    chart.current?.setOption(option, { notMerge: true, lazyUpdate: false });
  }, [option]);
  return (
    <div ref={ref} className={className} style={style} role="img" aria-label={label} tabIndex={tabIndex}
      onKeyDown={onKeyDown ? (e) => onKeyDown(e, chart.current) : undefined} />
  );
}

export const TOOLTIP_BASE = {
  backgroundColor: '#14171f',
  borderWidth: 0,
  padding: [8, 12],
  textStyle: { color: '#ffffff', fontSize: 13, fontFamily: "'Onest', system-ui, sans-serif", lineHeight: 19 },
  extraCssText: 'border-radius:8px;box-shadow:0 4px 14px rgba(20,23,31,.18);white-space:nowrap;',
};
