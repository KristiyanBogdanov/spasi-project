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

import { axisFraction, niceMax, niceStep, yRange } from '../../src/charts/TrendLine';
import { classOf, legendOf } from '../../src/lib/scales';

describe('trend line helpers', () => {
  it('nice numbers and fitted ranges', () => {
    expect(niceMax(4487)).toBe(5000);
    expect(niceMax(130)).toBe(150);
    expect(niceStep(2.25)).toBe(2.5);
    expect(yRange([45, 53], true)).toEqual({ y0: 44, y1: 54, step: 2 });
    expect(yRange([4487, 86], false)).toEqual({ y0: 0, y1: 5000, step: 1250 });
  });
  it('maps time to the broken axis', () => {
    const f = axisFraction(versions, 0);
    expect(f(Date.parse('2019-07-31T00:00:00Z'))).toBeCloseTo(0);
    expect(f(Date.parse('2026-09-25T00:00:00Z'))).toBeCloseTo(1);
  });
});

describe('map scales', () => {
  it('classes for every scale', () => {
    expect(classOf('count', 0)).toBe(0);
    expect(classOf('count', 2)).toBe(1);
    expect(classOf('count', 100)).toBe(5);
    expect(classOf('sports', 1)).toBe(1);
    expect(classOf('sport', 0)).toBe(0);
    expect(classOf('sport', 10)).toBe(4);
    expect(classOf('dcount', 49)).toBe(0);
    expect(classOf('dcount', 500)).toBe(4);
    expect(classOf('dsport', 25)).toBe(4);
    expect(classOf('change', -3)).toBe(0);
    expect(classOf('change', 0)).toBe(2);
    expect(classOf('change', 10)).toBe(5);
    expect(classOf('sportchange', -1)).toBe(1);
    expect(classOf('sportchange', 2)).toBe(4);
    expect(classOf('dchange', 50)).toBe(5);
    expect(classOf('dsportchange', 3)).toBe(4);
    expect(classOf('change', 5, true)).toBe(-1);
    expect([29, 30, 39, 40, 49, 50, 69, 70].map((v) => classOf('dsports', v))).toEqual([0, 1, 1, 2, 2, 3, 3, 4]);
  });
  it('legend counts and the hatched "без клубове" item last', () => {
    const l = legendOf('change', [0, 1, -5, 0], [true, false, false, false]);
    expect(l[l.length - 1].label).toBe('без клубове (1)');
    expect(l.find((e) => e.label.startsWith('0 '))!.label).toBe('0 (1)');
  });
});
