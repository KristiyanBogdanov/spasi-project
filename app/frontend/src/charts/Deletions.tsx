// „Заличени клубове по година“: stacked columns by sport or reason (spec §11.6.5).
import { useMemo } from 'react';
import type { DeletionsData } from '../api/hooks';
import { fmt } from '../lib/format';
import { FONT, type EChartsOption } from './echarts';
import { EChart, TOOLTIP_BASE } from './EChart';
import { SrTable } from '../components/ui';
import { deletionsTable, tableStrings } from './timeTables';

export const DEL_COLORS = ['#1d4ed8', '#c2417a', '#7c3aed', '#8a6d00'];
export const DEL_OTHER = '#c9ced8';

export function keyColor(data: DeletionsData, k: number): string {
  return data.keys[k].key === 'other' ? DEL_OTHER : DEL_COLORS[k];
}

/** „до 25.09“ (day precision) or „до 04.2022“ (month precision). */
export function partialNote(label: string | undefined): string {
  if (!label) return '';
  return label.length === 7 ? 'до ' + label.slice(5) + '.' + label.slice(0, 4) : 'до ' + label.slice(8) + '.' + label.slice(5, 7);
}

export function buildDeletionsOption(data: DeletionsData): EChartsOption {
  const years = data.years.map((y) => String(y.year));
  const topIdx = data.years.map((y) => {
    let top = -1;
    y.values.forEach((n, k) => { if (n > 0) top = k; });
    return top;
  });
  return {
    animation: false,
    aria: { enabled: true, label: { description: data.by === 'reason' ? 'Заличени клубове по година и основание' : 'Заличени клубове по година и спорт' } },
    grid: { left: 4, right: 4, top: 24, bottom: 40 },
    xAxis: {
      type: 'category', data: years, axisTick: { show: false }, axisLine: { lineStyle: { color: '#9aa1ad' } },
      axisLabel: {
        interval: 0, margin: 8, fontFamily: FONT, color: '#5b6270', fontSize: 12, lineHeight: 15,
        formatter: (val: string, idx: number) => {
          const note = partialNote(data.years[idx]?.partial_until);
          return note ? `${val}\n{n|${note}}` : val;
        },
        rich: { n: { fontSize: 11, color: '#5b6270', fontFamily: FONT, lineHeight: 14 } },
      },
    },
    yAxis: { type: 'value', show: false, max: (e: { max: number }) => e.max * 1.08 },
    tooltip: { ...TOOLTIP_BASE, trigger: 'item', formatter: (p: { name: string; seriesName: string; value: number }) => `${p.name}, ${p.seriesName}: ${fmt(p.value)}` },
    series: data.keys.map((k, j) => ({
      type: 'bar', name: k.key === 'other' ? 'други' : k.label, stack: 'all', barMaxWidth: 56, barCategoryGap: '20%',
      itemStyle: { color: keyColor(data, j), borderColor: '#ffffff', borderWidth: 1 },
      emphasis: { disabled: true },
      data: data.years.map((y, i) => ({
        value: y.values[j],
        itemStyle: topIdx[i] === j ? { borderRadius: [4, 4, 0, 0] } : undefined,
        label: topIdx[i] === j ? { show: true, position: 'top', formatter: fmt(y.total), color: '#14171f', fontSize: 13, fontWeight: 600, fontFamily: FONT, distance: 4 } : undefined,
      })),
    })),
  };
}

export function DeletionsChart({ data }: { data: DeletionsData }) {
  const option = useMemo(() => buildDeletionsOption(data), [data]);
  const label = data.by === 'reason' ? 'Заличени клубове по година и основание' : 'Заличени клубове по година и спорт';
  return (
    <>
      <EChart option={option} label={label} style={{ width: '100%', height: 280 }} />
      {(() => {
        const t = deletionsTable(data);
        return <SrTable caption={label} header={t.header} rows={tableStrings(t)} />;
      })()}
    </>
  );
}

export function DeletionLegend({ data }: { data: DeletionsData }) {
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 14px', fontSize: 13, color: '#4b5260' }}>
      {data.keys.map((k, j) => (
        <span key={k.key} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <span style={{ width: 12, height: 12, borderRadius: 3, background: keyColor(data, j) }} />
          {k.key === 'other' ? 'други' : k.label}
        </span>
      ))}
    </div>
  );
}
