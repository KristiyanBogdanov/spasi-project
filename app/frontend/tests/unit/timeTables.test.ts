import { describe, expect, it } from 'vitest';
import type { VersionInfo } from '../../src/api/client';
import type { DeletionsData } from '../../src/api/hooks';
import { cellText, deletionsTable, flowTable, tableStrings, trendsCardTable, trendTable } from '../../src/charts/timeTables';

const V = (label: string, as_of: string): VersionInfo => ({ label, as_of, display: label, precision: label.length === 7 ? 'month' : 'day' });
const versions = [V('2019-07', '2019-07-31'), V('2020-12', '2020-12-31'), V('2021-01', '2021-01-31'), V('2022-04', '2022-04-30'), V('2025-08-21', '2025-08-21'), V('2026-09-25', '2026-09-25')];

describe('time chart tables', () => {
  it('trends card: line rows joined with flows by version, „–“ for the first version', () => {
    const t = trendsCardTable(versions, [86, 3000, 3100, 3830, 4343, 4487], [86, 2914, 120, 780, 70, 62], [0, 0, 20, 388, 12, 0]);
    expect(t.header).toEqual(['Версия', 'Клубове', 'Вписани', 'Отпаднали']);
    expect(t.rows).toHaveLength(versions.length);
    expect(tableStrings(t)[0]).toEqual(['07.2019', '86', '–', '–']);
    expect(tableStrings(t)[3]).toEqual(['04.2022', '3 830', '+780', '−388']);
    expect(tableStrings(t)[5]).toEqual(['25.09.2026', '4 487', '+62', '0']); // zero without a sign (I-49)
    expect(t.rows[5].version).toBe(5);
  });
  it('line table starts at `from`; one column per place, or „Клубове“ for one series', () => {
    const one = trendTable(versions, [{ name: 'Габрово', values: [1, 2, 3, 4, 5, 6] }], 2, 'Клубове');
    expect(one.header).toEqual(['Версия', 'Клубове']);
    expect(one.rows).toHaveLength(versions.length - 2);
    expect(one.rows[0].version).toBe(2);
    const many = trendTable(versions, [{ name: 'Габрово', values: [1, 2, 3, 4, 5, 6] }, { name: 'Севлиево', values: [6, 5, 4, 3, 2, 1] }], 2, 'Клубове');
    expect(many.header).toEqual(['Версия', 'Габрово', 'Севлиево']);
    expect(tableStrings(many)[0]).toEqual(['01.2021', '3', '4']);
  });
  it('flows table from the second version', () => {
    const f = flowTable(versions, [86, 1, 2, 3, 4, 5], [0, 0, 0, 0, 0, 1]);
    expect(f.rows).toHaveLength(versions.length - 1);
    expect(f.rows[0].key).toBe('2020-12');
  });
  it('deletions: keys of the grouping, total, partial year note', () => {
    const d: DeletionsData = { v: '2026-09-25', by: 'sport', without_date: 0,
      keys: [{ key: 'футбол', label: 'футбол', name: 'футбол' }, { key: 'other', label: 'други', name: 'други' }],
      years: [{ year: 2025, total: 3, values: [2, 1] }, { year: 2026, total: 1070, values: [1000, 70], partial_until: '2026-09-25' }] };
    const t = deletionsTable(d);
    expect(t.header).toEqual(['Година', 'футбол', 'други', 'Общо']);
    expect(tableStrings(t)[1]).toEqual(['2026 (до 25.09)', '1 000', '70', '1 070']);
    expect(cellText({ kind: 'none' })).toBe('–');
  });
});
