// Table form of the time charts (FEATURE_TABLE_VIEW §2). One helper per chart returns { header, rows }; the hidden
// screen-reader table and the visible „Таблица“ view are both built from it, so they cannot diverge.
import type { VersionInfo } from '../api/client';
import type { DeletionsData } from '../api/hooks';
import { fmt, minusCount, plusCount, vlab } from '../lib/format';
import { partialNote } from './Deletions';

/** A cell keeps its raw value; ``kind`` says how it is shown. */
export type Cell =
  | { kind: 'text'; text: string }
  | { kind: 'num'; value: number }
  | { kind: 'plus'; value: number } // added: „+27“, zero „0“
  | { kind: 'minus'; value: number } // removed: „−16“, zero „0“
  | { kind: 'none' }; // no value (first version has no flows): „–“

export interface TableRow { key: string; version?: number; cells: Cell[] } // version: index into the version list
export interface TimeTableData { header: string[]; rows: TableRow[] }

export function cellText(c: Cell): string {
  switch (c.kind) {
    case 'text': return c.text;
    case 'num': return fmt(c.value);
    case 'plus': return plusCount(c.value);
    case 'minus': return minusCount(c.value);
    default: return '–';
  }
}

/** Plain strings for the hidden SrTable. */
export function tableStrings(t: TimeTableData): (string | number)[][] {
  return t.rows.map((r) => r.cells.map(cellText));
}

/** Line chart: Версия · one column per series, versions from ``from`` on (TrendLine). */
export function trendTable(versions: VersionInfo[], series: { name: string; values: number[] }[], from: number,
  valueHeader?: string): TimeTableData {
  const header = ['Версия', ...(series.length === 1 && valueHeader ? [valueHeader] : series.map((s) => s.name))];
  const rows = versions.slice(from).map((x, k) => ({
    key: x.label, version: from + k,
    cells: [{ kind: 'text', text: vlab(x.label) } as Cell, ...series.map((s) => ({ kind: 'num', value: s.values[from + k] }) as Cell)],
  }));
  return { header, rows };
}

/** Flows: Версия · Вписани · Отпаднали from the second version on (Flows). */
export function flowTable(versions: VersionInfo[], added: (number | null)[], removed: (number | null)[]): TimeTableData {
  return {
    header: ['Версия', 'Вписани', 'Отпаднали'],
    rows: versions.slice(1).map((x, k) => ({
      key: x.label, version: k + 1,
      cells: [{ kind: 'text', text: vlab(x.label) }, { kind: 'plus', value: added[k + 1] ?? 0 }, { kind: 'minus', value: removed[k + 1] ?? 0 }],
    })),
  };
}

/** Card „Клубове във всяка версия на регистъра“: the line rows joined with the flows rows by version label. */
export function trendsCardTable(versions: VersionInfo[], clubs: number[], added: (number | null)[], removed: (number | null)[]): TimeTableData {
  const line = trendTable(versions, [{ name: 'Клубове', values: clubs }], 0, 'Клубове');
  const flows = new Map(flowTable(versions, added, removed).rows.map((r) => [r.key, r.cells]));
  return {
    header: ['Версия', 'Клубове', 'Вписани', 'Отпаднали'],
    rows: line.rows.map((r) => {
      const f = flows.get(r.key);
      return { ...r, cells: [...r.cells, ...(f ? f.slice(1) : [{ kind: 'none' } as Cell, { kind: 'none' } as Cell])] };
    }),
  };
}

/** Deletions: Година · one column per key of the active grouping · Общо; the current year „2026 (до 25.09)“. */
export function deletionsTable(data: DeletionsData): TimeTableData {
  return {
    header: ['Година', ...data.keys.map((k) => (k.key === 'other' ? 'други' : k.label)), 'Общо'],
    rows: data.years.map((y) => {
      const note = partialNote(y.partial_until);
      return {
        key: String(y.year),
        cells: [{ kind: 'text', text: note ? `${y.year} (${note})` : String(y.year) } as Cell, ...y.values.map((n) => ({ kind: 'num', value: n }) as Cell),
          { kind: 'num', value: y.total } as Cell],
      };
    }),
  };
}
