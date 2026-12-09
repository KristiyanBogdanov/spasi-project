// Screen 3 · Спортове и федерации (spec §12.3; design boards 3, „Спортове · Федерации“, „Спортове · търсене…“).
import { useHeatmap, useSports, type SportRow } from '../api/hooks';
import { useV } from '../app/Layout';
import { useLinkTo, useParam } from '../app/state';
import { HeatLegend, heatmapBody, HeatTable } from '../charts/Heatmap';
import {
  CollapseButton, Card, CardError, DivergingList, Empty, ExportButtons, RankList, SearchInput, Segmented, SkeletonCard, splitChanges, type DivRow } from '../components/ui';
import { downloadCsv } from '../lib/csv';
import { fmt, lowerBg, vlab } from '../lib/format';
import { exportPng } from '../lib/png';
import { divergingListBody, rankListBody } from '../lib/pngLists';
import { fileName } from '../lib/translit';

export function SportsScreen() {
  const { v, b } = useV();
  const linkTo = useLinkTo();
  const [tabP, setTab] = useParam('tab', 'sports');
  const [chgP, setChg] = useParam('chg', 'clubs');
  const [q, setQ] = useParam('q', '');
  const [all, setAll] = useParam('all', '');
  const fed = tabP === 'federations';
  const chg = !fed && chgP === 'munis' ? 'munis' : 'clubs';
  const list = useSports(v, b, fed ? 'federations' : 'sports');
  const heat = useHeatmap(v, !fed);
  const items = list.data && list.data.kind === (fed ? 'federations' : 'sports') ? list.data.items : null;
  const labelW = fed ? 240 : 170;
  const noun = fed ? 'федерация' : 'спорт';
  const kindPart = fed ? 'federatsii' : 'sportove';

  const ranked = items ? items.filter((x) => x.clubs > 0) : [];
  const term = lowerBg(q.trim());
  const hits = term ? ranked.filter((x) => lowerBg(x.name).includes(term) || lowerBg(x.short).includes(term)) : ranked;
  const shown = all === '1' || term ? hits : hits.slice(0, 15);
  const rankRows = shown.map((x) => ({
    key: x.slug, name: x.short, value: x.clubs,
    tip: fed ? `${x.name}: ${fmt(x.clubs)}` : `${x.name}: ${fmt(x.clubs)} клуба в ${fmt(x.municipalities_with_club ?? 0)} общини`,
    to: fed ? undefined : linkTo('/sport/' + x.slug),
  }));
  const val = (x: SportRow, cur: boolean) => (chg === 'munis' ? (cur ? x.municipalities_with_club : x.municipalities_with_club_b) ?? 0 : cur ? x.clubs : x.clubs_b);
  const changes: DivRow[] = (items ?? []).map((x) => ({ key: x.slug, name: x.short, d: val(x, true) - val(x, false), w: x.clubs, tip: `${x.name}: ${fmt(val(x, false))} → ${fmt(val(x, true))}` }));
  const { up, down } = splitChanges(changes, 8, 8);

  const rankTitle = fed ? 'Клубове по федерация' : 'Клубове по спорт';
  const chgTitle = fed ? 'Изменение по федерация' : 'Изменение по спорт';
  const chgSub = chg === 'munis' ? ' · общини с клуб' : '';
  const onRankPng = () => exportPng({ title: rankTitle, subtitle: (term ? `„${q.trim()}“ · ` : '') + 'данни към ' + vlab(v), versionDisplay: vlab(v),
    filename: fileName(['klubove-po-' + (fed ? 'federatsia' : 'sport')], v, 'png'), body: async () => rankListBody(hits.map((x) => ({ name: x.short, value: x.clubs })), labelW) });
  const onRankCsv = () => downloadCsv(fileName(['klubove-po-' + (fed ? 'federatsia' : 'sport')], v, 'csv'),
    fed ? ['име', 'клубове'] : ['име', 'клубове', 'общини_с_клуб'], hits.map((x) => (fed ? [x.name, x.clubs] : [x.name, x.clubs, x.municipalities_with_club])));
  const onChgPng = () => exportPng({ title: chgTitle, subtitle: (chg === 'munis' ? 'Общини с клуб · ' : 'Клубове · ') + 'данни към ' + vlab(v) + ' · спрямо ' + vlab(b),
    versionDisplay: vlab(v), filename: fileName(['izmenenie-po-' + (fed ? 'federatsia' : 'sport'), chg === 'munis' ? 'obshtini' : ''], v, 'png'),
    body: async () => divergingListBody(up, down, labelW) });
  const onChgCsv = () => {
    const byKey = Object.fromEntries((items ?? []).map((x) => [x.slug, x]));
    downloadCsv(fileName(['izmenenie-po-' + (fed ? 'federatsia' : 'sport'), chg === 'munis' ? 'obshtini' : ''], v, 'csv', b), ['име', b, v, 'изменение'],
      [...up, ...down].map((r) => [byKey[r.key].name, val(byKey[r.key], false), val(byKey[r.key], true), r.d]));
  };

  return (
    <main className="main">
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px 24px', alignItems: 'flex-end', justifyContent: 'space-between' }}>
        <h1 className="h1">Спортове и федерации</h1>
        <Segmented label="Раздел" value={fed ? 'federations' : 'sports'} onChange={(t) => setTab(t, { q: null, all: null, chg: null })}
          options={[{ id: 'sports', label: 'Спортове' }, { id: 'federations', label: 'Федерации' }]} />
      </div>
      <div className="grid2" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(500px, 100%), 1fr))' }}>
        <Card title={rankTitle} right={<ExportButtons onPng={hits.length ? onRankPng : undefined} onCsv={items ? onRankCsv : undefined} />}>
          <SearchInput placeholder={fed ? 'Търси федерация' : 'Търси спорт'} value={q} onChange={setQ} width="100%" />
          {list.isError ? <CardError onRetry={() => list.refetch()} /> : !items ? <SkeletonInline /> : term && hits.length === 0 ? (
            <Empty>Няма {noun}, който съдържа „{q.trim()}“.</Empty>
          ) : (
            <RankList rows={rankRows} labelW={labelW} max={hits[0]?.clubs} />
          )}
          {!term && hits.length > 15 && (
            <CollapseButton expanded={all === '1'} onToggle={() => setAll(all === '1' ? '' : '1')} more={'Покажи всички ' + hits.length} less="Покажи първите 15" />
          )}
        </Card>
        <Card title={chgTitle} right={<ExportButtons onPng={up.length + down.length ? onChgPng : undefined} onCsv={items ? onChgCsv : undefined} />}>
          {!fed && (
            <Segmented small label="Показател" value={chg} onChange={(c) => setChg(c)} options={[{ id: 'clubs', label: 'Клубове' }, { id: 'munis', label: 'Общини с клуб' }]} />
          )}
          {list.isError ? <CardError onRetry={() => list.refetch()} /> : !items ? <SkeletonInline /> : up.length + down.length ? (
            <DivergingList up={up} down={down} labelW={labelW} />
          ) : (
            <Empty>Няма изменение{chgSub ? ' в броя общини с клуб' : ' в броя клубове'}.</Empty>
          )}
        </Card>
      </div>
      {!fed && (
        <Card title="Спортове по области" sub="% от клубовете в областта"
          right={<>
            <HeatLegend />
            <ExportButtons
              onPng={heat.data ? () => exportPng({ title: 'Спортове по области', subtitle: '% от клубовете в областта · данни към ' + vlab(v), versionDisplay: vlab(v),
                filename: fileName(['sportove-po-oblasti'], v, 'png'), legend: { items: [['под 2', 0], ['2–4', 1], ['5–9', 2], ['10–19', 3], ['20–29', 4], ['30+', 5]].map(([l, k]) => ({ label: String(l), color: ['#eef3fe', '#c7d8fb', '#8db0f4', '#4a7fe6', '#1d4ed8', '#143b9e'][k as number] })) },
                body: async () => heatmapBody(heat.data!) }) : undefined}
              onCsv={heat.data ? () => downloadCsv(fileName(['sportove-po-oblasti', kindPart === 'sportove' ? '' : kindPart], v, 'csv'),
                ['област', 'клубове', ...heat.data!.sport_names.map((s) => s.name + ' %')],
                heat.data!.rows.map((r) => [r.name, r.clubs, ...r.values.map((n) => (r.clubs ? Math.round((n / r.clubs) * 100) : 0))])) : undefined} />
          </>}>
          {heat.isError ? <CardError onRetry={() => heat.refetch()} /> : heat.data && heat.data.v === v ? <HeatTable data={heat.data} linkTo={linkTo} /> : <SkeletonCard h={600} />}
        </Card>
      )}
    </main>
  );
}

function SkeletonInline() {
  return <div className="skel" style={{ height: 420 }} aria-hidden="true" />;
}
