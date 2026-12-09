import { describe, expect, it } from 'vitest';
import { chipLabel, fmt, minusCount, monthYear, pct, plusCount, sgn, share1, sofiaDate, vlab } from '../../src/lib/format';

describe('format', () => {
  it('uses a non-breaking thousands separator', () => {
    expect(fmt(4487)).toBe('4 487');
    expect(fmt(1070)).toBe('1 070');
    expect(fmt(53)).toBe('53');
  });
  it('signs changes with + and U+2212', () => {
    expect(sgn(144)).toBe('+144');
    expect(sgn(-3)).toBe('−3');
    expect(sgn(0)).toBe('0');
    expect(sgn(-1200)).toBe('−1 200');
  });
  it('formats percent change only for b >= 10', () => {
    expect(pct(50, 53)).toBe('+6,0%');
    expect(pct(31, 29)).toBe('−6,5%');
    expect(pct(10, 11)).toBe('+10,0%');
    expect(pct(9, 11)).toBe('');
    expect(pct(20, 20)).toBe('0,0%');
  });
  it('formats shares and versions', () => {
    expect(share1(89 / 4487)).toBe('2,0%');
    expect(vlab('2026-09-25')).toBe('25.09.2026');
    expect(vlab('2022-04')).toBe('04.2022');
    expect(chipLabel('2026-09-25')).toBe('25 сеп');
    expect(chipLabel('2022-04')).toBe('апр');
    expect(monthYear('2019-12-03')).toBe('12.2019');
  });
  it('shows the check date in Europe/Sofia', () => {
    expect(sofiaDate('2026-12-08T23:30:00Z')).toBe('09.12.2026');
  });
});

describe('signed counts (FIX_SPEC_1 C2)', () => {
  it('prints zero without a sign', () => {
    expect(plusCount(0)).toBe('0');
    expect(minusCount(0)).toBe('0');
    expect(plusCount(1070)).toBe('+1 070');
    expect(minusCount(58)).toBe('−58');
  });
});
