import { describe, expect, it } from 'vitest';
import type { VersionInfo } from '../../src/api/client';
import { buildCsv } from '../../src/lib/csv';
import { fileName, filePart, transliterate } from '../../src/lib/translit';
import { axisBreaks, defaultBaseIndex, fillEndIndex, from2021Index } from '../../src/lib/versions';

const V = (label: string, as_of: string): VersionInfo => ({ label, as_of, display: label, precision: label.length === 7 ? 'month' : 'day' });
const versions = [
  V('2019-07', '2019-07-31'), V('2020-10', '2020-10-31'), V('2020-12', '2020-12-31'), V('2021-01', '2021-01-31'),
  V('2022-04', '2022-04-30'), V('2025-01', '2025-01-31'), V('2025-08-21', '2025-08-21'), V('2025-11-20', '2025-11-20'), V('2026-09-25', '2026-09-25'),
];

describe('versions', () => {
  it('default comparison version', () => {
    expect(versions[defaultBaseIndex(versions, 8)].label).toBe('2025-08-21');
    expect(defaultBaseIndex(versions, 0)).toBe(0);
    expect(versions[defaultBaseIndex(versions, 5)].label).toBe('2022-04');
  });
  it('breaks only over gaps longer than six months', () => {
    expect(axisBreaks(versions)).toEqual([[0, 1], [3, 4], [4, 5], [5, 6], [7, 8]]); // 08.2025 -> 11.2025 (3 months) is not a break
  });
  it('initial filling and profile start', () => {
    expect(fillEndIndex(versions)).toBe(2);
    expect(from2021Index(versions)).toBe(3);
  });
});

describe('csv', () => {
  it('has a BOM, CRLF, escaping and plain numbers', () => {
    const s = buildCsv(['име', 'клубове'], [['ФК „А, Б“', 1070], ['x"y', 4.5], ['z', null]]);
    expect(s.startsWith('﻿име,клубове\r\n')).toBe(true);
    expect(s).toContain('"ФК „А, Б“",1070\r\n');
    expect(s).toContain('"x""y",4.5\r\n');
    expect(s.endsWith('z,\r\n')).toBe(true);
  });
});

describe('file names', () => {
  it('transliterates Bulgarian', () => {
    expect(transliterate('Габрово')).toBe('gabrovo');
    expect(filePart('Стара Загора')).toBe('stara-zagora');
    expect(filePart('София (столица)')).toBe('sofia-stolitsa');
    expect(fileName(['obshtini'], '2026-09-25', 'csv', '2025-08-21')).toBe('sportatlas_obshtini_2026-09-25_vs_2025-08-21.csv');
    expect(fileName(['klubove', 'gabrovo'], '2026-09-25', 'csv')).toBe('sportatlas_klubove_gabrovo_2026-09-25.csv');
  });
});
