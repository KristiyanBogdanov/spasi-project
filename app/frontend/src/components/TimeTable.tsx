// „Графика | Таблица“ for the time charts (FEATURE_TABLE_VIEW §3).
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { useLocation } from 'react-router';
import { cellText, type Cell, type TimeTableData } from '../charts/timeTables';
import { Segmented } from './ui';

export type View = 'chart' | 'table';

/**
 * View state of one card (component state, not in the URL; resets with the page). The chart block's rendered
 * height is measured when switching to the table, so the table's scroll box takes the same height.
 */
export function useChartTableView() {
  const [view, setViewRaw] = useState<View>('chart');
  const chartRef = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState<number | null>(null);
  const { pathname } = useLocation();
  useEffect(() => setViewRaw('chart'), [pathname]); // a new page starts with the chart
  const setView = (v: View) => {
    if (v === 'table' && chartRef.current) setHeight(chartRef.current.getBoundingClientRect().height);
    setViewRaw(v);
  };
  return { view, setView, chartRef, height };
}

export function ViewSwitch({ view, onChange }: { view: View; onChange: (v: View) => void }) {
  return (
    <span className="viewswitch">
      <Segmented small label="Изглед" value={view} onChange={onChange} options={[{ id: 'chart', label: 'Графика' }, { id: 'table', label: 'Таблица' }]} />
    </span>
  );
}

const COLORS: Partial<Record<Cell['kind'], (v: number) => string>> = {
  plus: (v) => (v ? '#0f766e' : '#5b6270'),
  minus: (v) => (v ? '#c2410c' : '#5b6270'),
};

/**
 * Visible table: sticky header row and first column, scroll box as tall as the chart it replaces, opened scrolled
 * to the bottom (latest versions). Rows of v and b are bold, rows after b up to v carry the comparison band colour.
 */
export function TimeTable({ data, caption, maxHeight, iv, ib }: { data: TimeTableData; caption: string; maxHeight: number | null; iv?: number; ib?: number }) {
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, []);
  return (
    <div ref={box} className={'ttbox' + (data.header.length <= 3 ? ' narrow' : '')} style={{ maxHeight: maxHeight ? Math.max(200, Math.round(maxHeight)) : 420 }}>
      <table className="tbl ttable">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {data.header.map((h, k) => <th key={h + k} className={k ? 'r' : 'first'} scope="col">{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((r) => {
            const sel = r.version !== undefined && (r.version === iv || r.version === ib);
            const inWin = r.version !== undefined && iv !== undefined && ib !== undefined && r.version > ib && r.version <= iv;
            return (
              <tr key={r.key} className={(inWin ? 'win' : '') + (sel ? ' sel' : '')}>
                {r.cells.map((c, k) => cellNode(c, k))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function cellNode(c: Cell, k: number): ReactNode {
  if (k === 0) return <th key={k} scope="row" className="first">{cellText(c)}</th>;
  const color = c.kind === 'none' ? '#9aa1ad' : 'value' in c ? COLORS[c.kind]?.(c.value) : undefined;
  return <td key={k} className="r num" style={color ? { color, fontWeight: c.kind === 'plus' || c.kind === 'minus' ? 600 : undefined } : undefined}>{cellText(c)}</td>;
}
