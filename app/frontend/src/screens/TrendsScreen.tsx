// Screen 5 · Динамика (spec §12.5; design boards 5 and „Динамика · посочена версия“).
import { useMemo, useState } from 'react';
import { useDeletions, useTrends } from '../api/hooks';
import { useV } from '../app/Layout';
import { useParam } from '../app/state';
import { DeletionLegend, DeletionsChart, buildDeletionsOption, keyColor } from '../charts/Deletions';
import { FONT } from '../charts/echarts';
import { buildFlowOption, flowBreakGraphic, FlowLegend, FlowsChart, type FlowSpec } from '../charts/Flows';
import { breakGraphic, buildTrendOption, TrendChart, useIsPhone, type TrendSpec } from '../charts/TrendLine';
import { Card, CardError, ExportButtons, H1, Segmented, Skeleton } from '../components/ui';
import { downloadCsv } from '../lib/csv';
import { minusCount, plusCount, vlab } from '../lib/format';
import { echartsBody, exportPng, PNG_INNER, S } from '../lib/png';
import { fileName } from '../lib/translit';
import { TimeTable, useChartTableView, ViewSwitch } from '../components/TimeTable';
import { deletionsTable, trendsCardTable } from '../charts/timeTables';

export function TrendsScreen() {
  const { v, b, versions, iv, ib } = useV();
  const phone = useIsPhone();
  const [delP, setDel] = useParam('del', 'sport');
  const by = delP === 'reason' ? 'reason' : 'sport';
  const tq = useTrends(v, b);
  const dq = useDeletions(v, by);
  const [hi, setHi] = useState<number | null>(null);
  const tv = useChartTableView();
  const dv = useChartTableView();
  const t = tq.data && tq.data.v === v && tq.data.b === b ? tq.data : null;
  const line: TrendSpec | null = useMemo(() => (t ? {
    versions, series: [{ name: 'България', color: '#1d4ed8', values: t.series.map((s) => s.clubs) }], iv, ib, from: 0, zoom: false, marks: true,
    window: true, fillBand: true, compact: phone, leftAxis: phone ? 52 : 64, ariaLabel: 'Брой клубове във всяка версия на регистъра',
    flowsFoot: { added: t.series.map((s) => s.added), removed: t.series.map((s) => s.removed) },
  } : null), [t, versions, iv, ib, phone]);
  const flows: FlowSpec | null = useMemo(() => (t ? {
    versions, added: t.series.map((s) => s.added), removed: t.series.map((s) => s.removed), iv, ib, leftAxis: phone ? 52 : 64, compact: phone, hi,
  } : null), [t, versions, iv, ib, phone, hi]);
  const sumLabel = vlab(b) + ' – ' + vlab(v) + ': ';

  const trendCsv = () => {
    if (t) downloadCsv(fileName(['dinamika'], v, 'csv', b), ['версия', 'дата', 'клубове', 'вписани', 'отпаднали'],
      t.series.map((s) => [s.label, s.as_of, s.clubs, s.added, s.removed]));
  };
  const trendPng = async () => {
    if (!line || !flows || !t) return;
    const lineH = Math.round((PNG_INNER * 300) / 1152);
    const flowH = Math.round((PNG_INNER * 150) / 1152);
    const lc = await echartsBody(buildTrendOption({ ...line, compact: false, leftAxis: 64 }, PNG_INNER, lineH), lineH, undefined,
      (c) => ({ graphic: breakGraphic(c, versions, 0) }));
    const fc = await echartsBody(buildFlowOption({ ...flows, compact: false, leftAxis: 64, hi: null }, PNG_INNER), flowH, undefined,
      (c) => ({ graphic: flowBreakGraphic(c, versions) }));
    await exportPng({
      title: 'Клубове във всяка версия на регистъра', subtitle: 'Всички спортове · данни към ' + vlab(v) + ' · спрямо ' + vlab(b), versionDisplay: vlab(v),
      filename: fileName(['dinamika'], v, 'png'),
      body: async () => {
        const c = document.createElement('canvas');
        c.width = PNG_INNER * S;
        c.height = lc.height + fc.height + 34 * S;
        const g = c.getContext('2d')!;
        g.fillStyle = '#ffffff';
        g.fillRect(0, 0, c.width, c.height);
        g.drawImage(lc, 0, 0);
        g.drawImage(fc, 0, lc.height);
        g.scale(S, S);
        const y = (lc.height + fc.height) / S + 18;
        g.textBaseline = 'middle';
        g.font = `400 12.5px ${FONT}`;
        let x = 0;
        for (const [label, col] of [['вписани', '#0d9488'], ['отпаднали', '#ea580c']]) {
          g.fillStyle = col;
          g.fillRect(x, y - 5, 10, 10);
          g.fillStyle = '#4b5260';
          g.fillText(label, x + 16, y);
          x += 16 + g.measureText(label).width + 14;
        }
        g.fillStyle = '#6b7280';
        g.fillText('спрямо предходната версия', x, y);
        const parts: [string, string, number][] = [[sumLabel, '#4b5260', 400], [plusCount(t.window.added), t.window.added ? '#0f766e' : '#5b6270', 600], [' / ', '#4b5260', 400], [minusCount(t.window.removed), t.window.removed ? '#c2410c' : '#5b6270', 600]];
        let w = 0;
        for (const [txt, , wt] of parts) { g.font = `${wt} 12.5px ${FONT}`; w += g.measureText(txt).width; }
        let rx = PNG_INNER - w;
        for (const [txt, col, wt] of parts) { g.font = `${wt} 12.5px ${FONT}`; g.fillStyle = col; g.fillText(txt, rx, y); rx += g.measureText(txt).width; }
        return c;
      },
    });
  };
  const d = dq.data && dq.data.v === v && dq.data.by === by ? dq.data : null;
  const delCsv = () => {
    if (!d) return;
    const header = ['година', ...d.keys.map((k) => (k.key === 'other' ? 'други' : k.name)), 'общо', 'до_дата'];
    const until = (lab?: string) => (lab ? versions.find((x) => x.label === lab)?.as_of ?? '' : '');
    downloadCsv(fileName(['zalicheni', by === 'reason' ? 'osnovanie' : 'sport'], v, 'csv'), header, d.years.map((y) => [y.year, ...y.values, y.total, until(y.partial_until)]));
  };
  const delPng = async () => {
    if (!d) return;
    await exportPng({ title: 'Заличени клубове по година', subtitle: (by === 'reason' ? 'По основание' : 'По спорт') + ' · данни към ' + vlab(v), versionDisplay: vlab(v),
      filename: fileName(['zalicheni', by === 'reason' ? 'osnovanie' : 'sport'], v, 'png'),
      legend: { items: d.keys.map((k, j) => ({ label: k.key === 'other' ? 'други' : k.label, color: keyColor(d, j) })) },
      body: () => echartsBody(buildDeletionsOption(d), 280) });
  };

  return (
    <main className="main">
      <H1 title="Динамика" sub="Как се променя регистърът във времето (за цяла България)." />
      <Card title="Клубове във всяка версия на регистъра"
        right={<><ViewSwitch view={tv.view} onChange={tv.setView} /><ExportButtons onPng={t ? trendPng : undefined} onCsv={t ? trendCsv : undefined} /></>}>
        {tq.isError ? <CardError onRetry={() => tq.refetch()} /> : line && flows && t ? (
          tv.view === 'chart' ? (
            <div ref={tv.chartRef}>
              <TrendChart spec={line} aspect={phone ? [600, 380] : [1152, 300]} onHover={setHi} />
              <div style={{ marginTop: 4 }}>
                <FlowsChart spec={flows} aspect={phone ? [600, 200] : [1152, 150]} />
              </div>
              <FlowLegend sumLabel={sumLabel} added={t.window.added} removed={t.window.removed} />
            </div>
          ) : (
            <TimeTable caption="Клубове във всяка версия на регистъра" maxHeight={tv.height} iv={iv} ib={ib}
              data={trendsCardTable(versions, t.series.map((s) => s.clubs), t.series.map((s) => s.added), t.series.map((s) => s.removed))} />
          )
        ) : <Skeleton h={420} />}
      </Card>
      <Card title="Заличени клубове по година"
        right={<><ViewSwitch view={dv.view} onChange={dv.setView} /><ExportButtons onPng={d ? delPng : undefined} onCsv={d ? delCsv : undefined} /></>}>
        <Segmented small label="Групиране" value={by} onChange={(x) => setDel(x)} options={[{ id: 'sport', label: 'По спорт' }, { id: 'reason', label: 'По основание' }]} />
        {dq.isError ? <CardError onRetry={() => dq.refetch()} /> : d ? (
          dv.view === 'chart' ? (
            <div ref={dv.chartRef} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              <DeletionsChart data={d} />
              <DeletionLegend data={d} />
            </div>
          ) : (
            <TimeTable caption="Заличени клубове по година" maxHeight={dv.height} data={deletionsTable(d)} />
          )
        ) : <Skeleton h={260} />}
      </Card>
    </main>
  );
}
