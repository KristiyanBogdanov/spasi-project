// Screen 4 · Профил на спорт (spec §12.4, A.6; design boards 4 and „Профил на спорт · Футбол, области, Изменение“).
import { useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router';
import { ApiFailure, apiUrl, getJson } from '../api/client';
import { useSport, type ClubList } from '../api/hooks';
import { useV } from '../app/Layout';
import { useLinkTo, useParam } from '../app/state';
import { BgMap, buildMapOption, mapLegend, MapLegend, useMapGeo, type MapSpec } from '../charts/BgMap';
import { breakGraphic, buildTrendOption, TrendChart, useIsPhone, type TrendSpec } from '../charts/TrendLine';
import {
  CollapseButton,  Card, CardError, Crumbs, DivergingList, Empty, ExportButtons, NativeSelect, RankList, Segmented, Skeleton, SkeletonCard, splitChanges, Tiles,
  type DivRow,
} from '../components/ui';
import { downloadCsv, downloadUrl } from '../lib/csv';
import { capitalize, dec1, fmt, vlab } from '../lib/format';
import { echartsBody, exportPng } from '../lib/png';
import { HATCH, type ScaleName } from '../lib/scales';
import { fileName } from '../lib/translit';
import { from2021Index } from '../lib/versions';
import { NotFound } from './NotFound';
import { TimeTable, useChartTableView, ViewSwitch } from '../components/TimeTable';
import { trendTable } from '../charts/timeTables';

export function SportProfile() {
  const { slug = '' } = useParams();
  const vs = useV();
  const { v, b, meta, versions, iv, ib } = vs;
  const linkTo = useLinkTo();
  const navigate = useNavigate();
  const phone = useIsPhone();
  const [levelP, setLevel] = useParam('level', 'm');
  const [metricP, setMetric] = useParam('metric', 'clubs');
  const [district, setDistrict] = useParam('district', '');
  const level = levelP === 'd' ? 'd' : 'm';
  const chg = metricP === 'change';
  const sq = useSport(slug, v, b);
  const geo = useMapGeo();
  const [allSide, setAllSide] = useState(false);
  const tv = useChartTableView();
  useEffect(() => setAllSide(false), [level, chg, v, b]);
  const from = from2021Index(versions);
  const data = sq.data && sq.data.slug === slug ? sq.data : null;
  const unitNames = useMemo(() => Object.fromEntries((level === 'm' ? meta.municipalities : meta.districts).map((u) => [u.code, u.name])), [level, meta]);
  const spec: MapSpec | null = useMemo(() => {
    if (!data) return null;
    const rows = level === 'm' ? data.by_municipality : data.by_district;
    const by = Object.fromEntries(rows.map((r) => [r.code, r]));
    const values: Record<string, number> = {};
    const zero: Record<string, boolean> = {};
    for (const c of Object.keys(unitNames)) {
      const r = by[c];
      values[c] = r ? (chg ? r.clubs - r.clubs_b : r.clubs) : 0;
      zero[c] = !r || (r.clubs === 0 && r.clubs_b === 0);
    }
    const scale: ScaleName = level === 'm' ? (chg ? 'sportchange' : 'sport') : chg ? 'dsportchange' : 'dsport';
    return { level, values, zero: chg ? zero : null, scale, legendTitle: chg ? 'Изменение' : 'Клубове', names: unitNames };
  }, [data, level, chg, unitNames]);
  const trend: TrendSpec | null = useMemo(() => (data ? {
    versions, series: [{ name: capitalize(data.name), color: '#1d4ed8', values: data.series.map((s) => s.clubs) }], iv, ib, from, zoom: true, marks: true,
    window: true, fillBand: false, compact: phone, leftAxis: phone ? 44 : 56, ariaLabel: 'Брой клубове по спорта във всяка версия на регистъра',
  } : null), [data, versions, iv, ib, from, phone]);
  if (sq.error instanceof ApiFailure && sq.error.status === 404) return <NotFound />;
  const title = data ? capitalize(data.name) : meta.sports.find((s) => s.slug === slug) ? capitalize(meta.sports.find((s) => s.slug === slug)!.name) : '';
  const fedLine = data && data.federations.length ? data.federations[0].name + (data.federations.length > 1 ? ` и още ${data.federations.length - 1}` : '') : '';
  const where = level === 'm' ? 'по общини' : 'по области';
  const mapTitle = (chg ? 'Изменение в броя клубове ' : 'Клубове ') + where;
  const legend = spec ? mapLegend(spec, Object.keys(unitNames)) : [];

  // side list
  const rows = data ? (level === 'm' ? data.by_municipality : data.by_district) : [];
  const ranked = rows.filter((r) => r.clubs > 0).sort((x, y) => y.clubs - x.clubs || (unitNames[x.code] ?? '').localeCompare(unitNames[y.code] ?? '', 'bg'));
  const rankRows = (allSide ? ranked : ranked.slice(0, 12)).map((r) => ({ key: r.code, name: unitNames[r.code] ?? r.code, value: r.clubs, tip: (unitNames[r.code] ?? r.code) + ': ' + fmt(r.clubs) }));
  const changes: DivRow[] = rows.map((r) => ({ key: r.code, name: unitNames[r.code] ?? r.code, d: r.clubs - r.clubs_b, w: r.clubs, tip: `${unitNames[r.code] ?? r.code}: ${fmt(r.clubs_b)} → ${fmt(r.clubs)}` }));
  const split = splitChanges(changes, allSide ? Infinity : 6, allSide ? Infinity : 6);
  const fullSplit = splitChanges(changes);
  const canMore = chg ? fullSplit.up.length > 6 || fullSplit.down.length > 6 : ranked.length > 12;
  const sideTitle = chg ? 'Най-голямо изменение' : level === 'm' ? 'Общини с най-много клубове' : 'Области с най-много клубове';
  const lvlPart = level === 'm' ? 'obshtini' : 'oblasti';
  const sideCsv = () => chg
    ? downloadCsv(fileName([slug, 'izmenenie', lvlPart], v, 'csv', b), ['име', b, v, 'изменение'],
      [...fullSplit.up, ...fullSplit.down].map((r) => { const x = rows.find((y) => y.code === r.key)!; return [r.name, x.clubs_b, x.clubs, r.d]; }))
    : downloadCsv(fileName([slug, lvlPart], v, 'csv'), ['име', 'клубове'], ranked.map((r) => [unitNames[r.code] ?? r.code, r.clubs]));
  const mapPng = async () => {
    if (!spec || !geo.muni || !geo.dist) return;
    await exportPng({ title: mapTitle, subtitle: [title, 'данни към ' + vlab(v), ...(chg ? ['спрямо ' + vlab(b)] : [])].join(' · '), versionDisplay: vlab(v), map: true,
      boundaries: { version: meta.sources.boundaries_version ?? '', asOf: meta.sources.boundaries_as_of ?? '' },
      filename: fileName(['karta', lvlPart, chg ? 'izmenenie' : '', slug], v, 'png'),
      legend: { title: spec.legendTitle, items: legend.map((e) => ({ label: e.label, color: e.color === HATCH ? undefined : e.color, hatch: e.color === HATCH })) },
      body: () => echartsBody(buildMapOption(spec, geo.muni!, geo.dist!, false), Math.round(1120 * 415 / 640)) });
  };
  const mapCsv = () => {
    const header = ['код', ...(level === 'm' ? ['община', 'област'] : ['област']), 'спорт', 'клубове', 'клубове_' + b, 'изменение'];
    const units = level === 'm' ? meta.municipalities : meta.districts.map((d) => ({ ...d, district: d.code }));
    const by = Object.fromEntries(rows.map((r) => [r.code, r]));
    const dn = Object.fromEntries(meta.districts.map((d) => [d.code, d.name]));
    downloadCsv(fileName([lvlPart, slug], v, 'csv', b), header, units.map((u) => {
      const r = by[u.code] ?? { clubs: 0, clubs_b: 0 };
      return [u.code, ...(level === 'm' ? [u.name, dn[u.district]] : [u.name]), data?.name ?? '', r.clubs, r.clubs_b, r.clubs - r.clubs_b];
    }));
  };
  const trendCsv = () => { if (data) downloadCsv(fileName(['klubove-vav-vremeto', slug], v, 'csv'), ['версия', 'дата', data.name],
    versions.map((x, i) => [x.label, x.as_of, data.series[i]?.clubs ?? 0])); };
  const trendPng = async () => { if (trend) await exportPng({ title: 'Клубове във времето', subtitle: title + ' · данни към ' + vlab(v) + ' · спрямо ' + vlab(b), versionDisplay: vlab(v),
    filename: fileName(['klubove-vav-vremeto', slug], v, 'png'),
    body: () => echartsBody(buildTrendOption({ ...trend, compact: false, leftAxis: 56 }, 1120, Math.round(1120 * 260 / 1152)), Math.round(1120 * 260 / 1152), undefined, (c) => ({ graphic: breakGraphic(c, versions, from) })) }); };

  return (
    <main className="main">
      <Crumbs items={[{ label: 'Спортове', to: linkTo('/sportove') }, { label: title }]} />
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <h1 className="h1">{title}</h1>
        <span style={{ fontSize: 15, color: '#5b6270', minHeight: 22 }}>{fedLine}</span>
      </div>
      {sq.isError ? <CardError onRetry={() => sq.refetch()} /> : data ? (
        <Tiles items={[
          { label: 'Клубове', value: fmt(data.clubs), d: data.clubs - data.clubs_b, dtip: 'Изменение спрямо ' + vlab(b) },
          { label: 'Общини с клуб', value: fmt(data.municipalities_with_club), d: data.municipalities_with_club - data.municipalities_with_club_b, dtip: 'Изменение спрямо ' + vlab(b) },
          { label: 'Области с клуб', value: fmt(data.districts_with_club), d: data.districts_with_club - data.districts_with_club_b, dtip: 'Изменение спрямо ' + vlab(b) },
          { label: 'Дял от всички клубове', value: dec1(data.share * 100) + '%' },
        ]} />
      ) : <Skeleton h={96} />}
      <div className="filters" role="toolbar" aria-label="Филтри">
        <Segmented label="Ниво" value={level} onChange={(l) => setLevel(l)} options={[{ id: 'm', label: 'Общини' }, { id: 'd', label: 'Области' }]} />
        <span className="spacer" />
        <Segmented label="Показател" value={chg ? 'change' : 'clubs'} onChange={(m) => setMetric(m)} options={[{ id: 'clubs', label: 'Клубове' }, { id: 'change', label: 'Изменение' }]} />
      </div>
      <div className="split">
        <Card className="mapcard2" title={mapTitle} right={<ExportButtons onPng={spec ? mapPng : undefined} onCsv={data ? mapCsv : undefined} />}>
          {geo.isError ? <CardError onRetry={geo.refetch} /> : spec ? (
            <>
              <BgMap spec={spec} onSelect={(c) => navigate(linkTo((level === 'm' ? '/obshtina/' : '/oblast/') + c))} />
              <MapLegend title={spec.legendTitle} entries={legend} />
            </>
          ) : <Skeleton h={420} />}
        </Card>
        <Card className="sidecard" title={sideTitle} right={<ExportButtons onCsv={data ? sideCsv : undefined} table />}>
          {!data ? <Skeleton h={360} /> : chg ? (
            split.up.length + split.down.length ? <DivergingList up={split.up} down={split.down} labelW={140} /> : <Empty>Броят клубове е същият навсякъде.</Empty>
          ) : rankRows.length ? <RankList rows={rankRows} labelW={140} /> : <Empty>Няма вписани клубове.</Empty>}
          {canMore && (
            <CollapseButton className="push" expanded={allSide} onToggle={() => setAllSide(!allSide)} more="Покажи всички" less="Покажи по-малко" />
          )}
        </Card>
      </div>
      <Card title="Клубове във времето"
        right={<><ViewSwitch view={tv.view} onChange={tv.setView} /><ExportButtons onPng={trend ? trendPng : undefined} onCsv={data ? trendCsv : undefined} /></>}>
        {!trend ? <Skeleton h={250} /> : tv.view === 'chart' ? (
          <div ref={tv.chartRef}><TrendChart spec={trend} aspect={phone ? [600, 340] : [1152, 260]} /></div>
        ) : (
          <TimeTable caption="Клубове във времето" maxHeight={tv.height} iv={iv} ib={ib} data={trendTable(versions, trend.series, from, 'Клубове')} />
        )}
      </Card>
      {data ? <SportClubs slug={slug} v={v} district={district} setDistrict={setDistrict} /> : <SkeletonCard h={300} />}
    </main>
  );
}

async function fetchAll(slug: string, v: string, district: string): Promise<ClubList> {
  const first = await getJson<ClubList>(`sports/${slug}/clubs`, { v, district: district || undefined, limit: 500 });
  const items = [...first.items];
  while (items.length < first.total) {
    const next = await getJson<ClubList>(`sports/${slug}/clubs`, { v, district: district || undefined, limit: 500, offset: items.length });
    if (!next.items.length) break;
    items.push(...next.items);
  }
  return { ...first, items };
}

function SportClubs({ slug, v, district, setDistrict }: { slug: string; v: string; district: string; setDistrict: (d: string) => void }) {
  const { meta } = useV();
  const [all, setAll] = useState(false);
  useEffect(() => setAll(false), [slug, v, district]);
  const list = useQuery({
    queryKey: ['sportclubs', slug, v, district, all],
    queryFn: () => (all ? fetchAll(slug, v, district) : getJson<ClubList>(`sports/${slug}/clubs`, { v, district: district || undefined, limit: 50 })),
    placeholderData: (prev) => prev,
  });
  const districts = [...meta.districts].sort((x, y) => x.name.localeCompare(y.name, 'bg'));
  const data = list.data;
  return (
    <Card title="Клубове"
      right={<>
        <NativeSelect label="Област" value={district} onChange={setDistrict} options={[{ value: '', label: 'Всички области' }, ...districts.map((d) => ({ value: d.code, label: d.name }))]} />
        <ExportButtons table onCsv={() => downloadUrl(apiUrl('clubs.csv', { v, sport: slug, district: district || undefined }))} />
      </>}>
      {list.isError ? <CardError onRetry={() => list.refetch()} /> : !data ? <Skeleton h={300} /> : data.total === 0 ? (
        <Empty>Няма клуб в {district ? 'тази област' : 'регистъра'}.</Empty>
      ) : (
        <>
          <div className="tscroll">
            <table className="tbl clubs">
              <thead>
                <tr><th>Клуб</th><th>Община</th><th className="r">Вписан</th></tr>
              </thead>
              <tbody>
                {data.items.map((c, i) => (
                  <tr key={i}>
                    <td style={{ fontWeight: 600 }}>{c.name}</td>
                    <td style={{ color: '#5b6270' }}>{c.municipality}</td>
                    <td className="r num" style={{ color: '#5b6270' }}>{c.registration_month}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {data.total > 50 && (
            <CollapseButton expanded={all} onToggle={() => setAll(!all)} more="Покажи всички" less="Покажи по-малко" />
          )}
        </>
      )}
    </Card>
  );
}

