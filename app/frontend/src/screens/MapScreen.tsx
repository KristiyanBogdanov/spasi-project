// Screen 1 · Карта (spec §12.1, design board „1 · Карта (начало)“).
import { useEffect, useMemo } from 'react';
import { Link } from 'react-router';
import { useMapData, useOverview, usePlace, useSports, type MapUnit } from '../api/hooks';
import { useV } from '../app/Layout';
import { useLinkTo, useParam } from '../app/state';
import { BgMap, buildMapOption, mapLegend, MapLegend, useMapGeo, type MapSpec } from '../charts/BgMap';
import {
  CollapseButton,  Card, CardError, Combo, Empty, ExportButtons, H1, RankList, SearchInput, Segmented, Skeleton, SkeletonCard, Tiles, type TileItem,
} from '../components/ui';
import { downloadCsv } from '../lib/csv';
import { capitalize, clubsWord, dcol, fmt, lowerBg, sgn, vlab } from '../lib/format';
import { echartsBody, exportPng } from '../lib/png';
import { HATCH, type ScaleName } from '../lib/scales';
import { fileName } from '../lib/translit';

type Level = 'm' | 'd';
type Metric = 'clubs' | 'sports' | 'change';
type Sort = 'clubs' | 'sports' | 'change';

export function MapScreen() {
  const vs = useV();
  const { v, b, meta } = vs;
  const linkTo = useLinkTo();
  const [levelP, setLevel] = useParam('level', 'm');
  const [sport, setSport] = useParam('sport', '');
  const [metricP, setMetric] = useParam('metric', 'clubs');
  const [selP, setSel] = useParam('sel', '');
  const [q, setQ] = useParam('q', '');
  const [sortP, setSort] = useParam('sort', 'clubs');
  const [all, setAll] = useParam('all', '');
  const level: Level = levelP === 'd' ? 'd' : 'm';
  const sportInfo = meta.sports.find((s) => s.slug === sport);
  const hasSport = !!sportInfo;
  const metric: Metric = metricP === 'change' ? 'change' : metricP === 'sports' && !hasSport ? 'sports' : 'clubs';
  const sort: Sort = sortP === 'change' ? 'change' : sortP === 'sports' && !hasSport ? 'sports' : 'clubs';

  const ov = useOverview(v, b);
  // the „Спорт“ list: sports with at least one club in v, by clubs in v (FIX_SPEC_1 B2)
  const sportsQ = useSports(v, b, 'sports');
  const sportOptions = useMemo(() => {
    const present = (sportsQ.data?.items ?? []).filter((x) => x.clubs > 0);
    const opts = present.map((x) => ({ value: x.slug, label: capitalize(x.name) }));
    if (sportInfo && !present.some((x) => x.slug === sportInfo.slug)) opts.push({ value: sportInfo.slug, label: capitalize(sportInfo.name) });
    return [{ value: '', label: 'Всички спортове' }, ...opts];
  }, [sportsQ.data, sportInfo]);
  const mapQ = useMapData(v, b, level, hasSport ? sport : '');
  const units = mapQ.data && mapQ.data.level === level ? mapQ.data.units : null;
  const muniDistrict = useMemo(() => Object.fromEntries(meta.municipalities.map((m) => [m.code, m.district])), [meta]);
  const districtName = useMemo(() => Object.fromEntries(meta.districts.map((d) => [d.code, d.name])), [meta]);

  // ---------- selection follows the level (spec §11.7) ----------
  const allClubs = (u: MapUnit) => u.clubs_all ?? u.clubs;
  const selected = useMemo(() => {
    if (!units) return null;
    const byCode = (c: string) => units.find((u) => u.code === c) ?? null;
    const top = (pool: MapUnit[]) => [...pool].sort((x, y) => allClubs(y) - allClubs(x) || x.name.localeCompare(y.name, 'bg'))[0] ?? null;
    if (level === 'm') {
      if (selP && selP.length === 5) return byCode(selP) ?? top(units);
      if (selP && selP.length === 3) return top(units.filter((u) => u.district === selP)) ?? top(units);
      return top(units);
    }
    if (selP && selP.length === 5) return byCode(muniDistrict[selP]) ?? top(units);
    if (selP && selP.length === 3) return byCode(selP) ?? top(units);
    return top(units);
  }, [units, selP, level, muniDistrict]);
  useEffect(() => {
    // normalise a district code carried over from the district level to the chosen municipality
    if (level === 'm' && selected && selP.length === 3) setSel(selected.code);
  }, [level, selected, selP, setSel]);

  const changeLevel = (l: Level) => {
    if (l === level) return;
    const cur = selected?.code ?? '';
    setLevel(l, { sel: l === 'd' ? (cur.length === 5 ? muniDistrict[cur] : cur) || null : cur || null });
  };

  // ---------- map spec ----------
  const spec: MapSpec | null = useMemo(() => {
    if (!units) return null;
    const values: Record<string, number> = {};
    const zero: Record<string, boolean> = {};
    const names: Record<string, string> = {};
    for (const u of units) {
      names[u.code] = u.name;
      values[u.code] = metric === 'clubs' ? u.clubs : metric === 'sports' ? u.sports ?? 0 : u.clubs - u.clubs_b;
      zero[u.code] = u.clubs === 0 && u.clubs_b === 0;
    }
    let scale: ScaleName;
    let useZero = false;
    if (level === 'm') {
      scale = metric === 'clubs' ? (hasSport ? 'sport' : 'count') : metric === 'sports' ? 'sports' : hasSport ? 'sportchange' : 'change';
      useZero = metric === 'change';
    } else {
      scale = metric === 'clubs' ? (hasSport ? 'dsport' : 'dcount') : metric === 'sports' ? 'dsports' : hasSport ? 'dsportchange' : 'dchange';
      useZero = metric === 'change' && hasSport;
    }
    const legendTitle = metric === 'clubs' ? 'Клубове' : metric === 'sports' ? 'Спортове' : 'Изменение';
    return { level, values, zero: useZero ? zero : null, scale, legendTitle, selected: selected?.code, names };
  }, [units, metric, level, hasSport, selected]);
  const where = level === 'm' ? 'по общини' : 'по области';
  const mapTitle = (metric === 'clubs' ? 'Клубове' : metric === 'sports' ? 'Спортове' : 'Изменение в броя клубове') + ' ' + where;
  const legend = spec && units ? mapLegend(spec, units.map((u) => u.code)) : [];

  // ---------- tiles ----------
  const tiles: TileItem[] | null = ov.data
    ? [
        { label: 'Клубове', value: fmt(ov.data.clubs), d: ov.data.clubs - ov.data.clubs_b, dtip: 'Изменение спрямо ' + vlab(b),
          info: { head: fmt(ov.data.legal_entities) + ' юридически лица',
            text: 'Едно юридическо лице може да има повече от едно вписване в регистъра. В броя клубове се брои всяко вписване.' } },
        { label: 'Спортове', value: fmt(ov.data.sports), d: ov.data.sports - ov.data.sports_b, dtip: 'Изменение спрямо ' + vlab(b) },
        { label: 'Федерации', value: fmt(ov.data.federations), d: ov.data.federations - ov.data.federations_b, dtip: 'Изменение спрямо ' + vlab(b) },
        { label: 'Общини с клуб', value: fmt(ov.data.municipalities_with_club),
          d: ov.data.municipalities_with_club - ov.data.municipalities_with_club_b, dtip: 'Изменение спрямо ' + vlab(b) },
      ]
    : null;

  // ---------- exports ----------
  const geo = useMapGeo();
  const sportName = sportInfo?.name ?? '';
  const sportSlug = sportInfo?.slug ?? '';
  const subtitleParts = [hasSport ? capitalize(sportName) : 'Всички спортове', 'данни към ' + vlab(v)];
  if (metric === 'change') subtitleParts.push('спрямо ' + vlab(b));
  const onPng = async () => {
    if (!spec || !geo.muni || !geo.dist) return;
    const opt = buildMapOption({ ...spec, selected: undefined }, geo.muni, geo.dist, false);
    await exportPng({
      title: mapTitle, subtitle: subtitleParts.join(' · '), versionDisplay: vlab(v), map: true,
      boundaries: { version: meta.sources.boundaries_version ?? '', asOf: meta.sources.boundaries_as_of ?? '' },
      filename: fileName(['karta', level === 'm' ? 'obshtini' : 'oblasti', metric === 'change' ? 'izmenenie' : metric === 'sports' ? 'sportove' : '', sportSlug], v, 'png'),
      legend: { title: spec.legendTitle, items: legend.map((e) => ({ label: e.label, color: e.color === HATCH ? undefined : e.color, hatch: e.color === HATCH })) },
      body: () => echartsBody(opt, Math.round(1120 * 415 / 640)),
    });
  };
  const onCsv = () => {
    if (!units) return;
    const rows = sortedUnits(units, sort, hasSport);
    const isM = level === 'm';
    const header = ['код', ...(isM ? ['община', 'област'] : ['област']), ...(hasSport ? ['спорт'] : []), 'клубове', 'клубове_' + b, 'изменение', ...(hasSport ? [] : ['спортове'])];
    const data = rows.map((u) => [u.code, ...(isM ? [u.name, districtName[u.district ?? ''] ?? ''] : [u.name]), ...(hasSport ? [sportName] : []),
      u.clubs, u.clubs_b, u.clubs - u.clubs_b, ...(hasSport ? [] : [u.sports ?? 0])]);
    downloadCsv(fileName([isM ? 'obshtini' : 'oblasti', sportSlug], v, 'csv', b), header, data);
  };

  return (
    <main className="main">
      <H1 title="Спортни клубове в България" sub="Данни от официалния регистър на спортните клубове, обновявани всеки ден." />
      {tiles ? <Tiles items={tiles} /> : ov.isError ? <CardError onRetry={() => ov.refetch()} /> : <Skeleton h={96} />}
      <div className="filters" role="toolbar" aria-label="Филтри">
        <Segmented label="Ниво" options={[{ id: 'm', label: 'Общини' }, { id: 'd', label: 'Области' }]} value={level} onChange={(l) => changeLevel(l as Level)} />
        <Combo label="Спорт" value={hasSport ? sport : ''} searchPlaceholder="Търси спорт"
          options={sportOptions}
          onChange={(s) => {
            // „Спортове“ is not available with one sport; it falls back to „Клубове“ (spec §12.1, A.5)
            const extra: Record<string, string | null> = {};
            if (s && metricP === 'sports') extra.metric = null;
            if (s && sortP === 'sports') extra.sort = null;
            setSport(s, extra);
          }} />
        <span className="spacer" />
        <Segmented label="Показател" value={metric} onChange={(m) => setMetric(m)}
          options={hasSport ? [{ id: 'clubs', label: 'Клубове' }, { id: 'change', label: 'Изменение' }]
            : [{ id: 'clubs', label: 'Клубове' }, { id: 'sports', label: 'Спортове' }, { id: 'change', label: 'Изменение' }]} />
      </div>
      <div className="maprow">
        <Card className="mapcard" title={mapTitle} sub={hasSport ? capitalize(sportName) : undefined}
          right={<ExportButtons onPng={spec ? onPng : undefined} onCsv={units ? onCsv : undefined} />}>
          {mapQ.isError || geo.isError ? (
            <CardError onRetry={() => { mapQ.refetch(); geo.refetch(); }} />
          ) : spec ? (
            <>
              <BgMap spec={spec} onSelect={(c) => setSel(c)} />
              <MapLegend title={spec.legendTitle} entries={legend} />
            </>
          ) : (
            <Skeleton h={420} />
          )}
        </Card>
        <PlacePanel unit={selected} units={units} level={level} sportName={hasSport ? sportName : ''} v={v} b={b}
          districtName={districtName} muniCount={selected && level === 'd' ? meta.municipalities.filter((m) => m.district === selected.code).length : 0}
          linkTo={linkTo} />
      </div>
      {units ? (
        <UnitsTable units={units} level={level} hasSport={hasSport} sportName={sportName} q={q} setQ={setQ} sort={sort}
          setSort={setSort} all={all === '1'} setAll={(x) => setAll(x ? '1' : '')} districtName={districtName} onCsv={onCsv} linkTo={linkTo} />
      ) : mapQ.isError ? null : (
        <SkeletonCard h={360} />
      )}
    </main>
  );
}

function sortedUnits(units: MapUnit[], sort: Sort, hasSport: boolean): MapUnit[] {
  const key = (u: MapUnit) => (sort === 'sports' && !hasSport ? u.sports ?? 0 : sort === 'change' ? u.clubs - u.clubs_b : u.clubs);
  return [...units].sort((x, y) => key(y) - key(x) || y.clubs - x.clubs || x.name.localeCompare(y.name, 'bg'));
}

function PlacePanel({ unit, units, level, sportName, v, b, districtName, muniCount, linkTo }: {
  unit: MapUnit | null; units: MapUnit[] | null; level: Level; sportName: string; v: string; b: string;
  districtName: Record<string, string>; muniCount: number; linkTo: (p: string, e?: Record<string, string>) => string;
}) {
  const place = usePlace(unit?.code ?? '', v, b, !!unit && !sportName);
  const vsCtx = useV();
  if (!unit || !units) return <Card as="aside" className="panel" label="Избрано място"><Skeleton h={300} /></Card>;
  const isM = level === 'm';
  const rank = 1 + units.filter((u) => u.clubs > unit.clubs).length;
  const d = unit.clubs - unit.clubs_b;
  const share = unit.clubs_all ? Math.round((unit.clubs / unit.clubs_all) * 100) : 0;
  const sportsByslug = Object.fromEntries(vsCtx.meta.sports.map((s) => [s.slug, s]));
  const top = place.data && place.data.code === unit.code
    ? place.data.by_sport.filter((x) => x.clubs > 0).slice(0, 5).map((x) => ({
        key: x.slug, name: sportsByslug[x.slug]?.short ?? x.slug, value: x.clubs, tip: (sportsByslug[x.slug]?.name ?? x.slug) + ': ' + fmt(x.clubs),
      }))
    : null;
  const stats = [
    { v: fmt(unit.clubs), d, l: sportName ? (unit.clubs === 1 ? 'клуб по ' : 'клуба по ') + sportName : clubsWord(unit.clubs), tip: undefined },
    sportName ? { v: share + '%', d: null, l: 'от клубовете', tip: undefined } : { v: fmt(unit.sports ?? 0), d: null, l: 'спорта', tip: undefined },
    { v: String(rank), d: null, l: 'място', tip: isM ? `сред ${units.length} общини` : `сред ${units.length} области` },
  ];
  return (
    <Card as="aside" className="panel" label="Избрано място">
      <div className="ptitle">
        <span className="pkind">{isM ? 'Община' : 'Област'}</span>
        <h2 className="pname">{unit.name}</h2>
        <span className="psub">{isM ? 'област ' + (districtName[unit.district ?? ''] ?? '') : muniCount + (muniCount === 1 ? ' община' : ' общини')}</span>
      </div>
      <div className="pstats">
        {stats.map((s) => (
          <div className="pstat" key={s.l} title={s.tip}>
            <span className="top">
              <span className="v">{s.v}</span>
              {s.d !== null && (
                <span className="d" style={{ color: dcol(s.d) }} title={'Изменение спрямо ' + vlab(b)}>
                  {sgn(s.d)}
                </span>
              )}
            </span>
            <span className="l">{s.l}</span>
          </div>
        ))}
      </div>
      {!sportName && (
        <div className="ptop">
          <span className="ptop-title">Спортове с най-много клубове</span>
          {top ? top.length ? <RankList rows={top} labelW={150} /> : <Empty>Няма вписани клубове.</Empty> : <Skeleton h={140} />}
        </div>
      )}
      <Link className="btn-primary" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', textDecoration: 'none' }}
        to={linkTo(isM ? `/obshtina/${unit.code}` : `/oblast/${unit.code}`)}>
        {isM ? 'Профил на общината' : 'Профил на областта'}
      </Link>
    </Card>
  );
}

function UnitsTable({ units, level, hasSport, sportName, q, setQ, sort, setSort, all, setAll, districtName, onCsv, linkTo }: {
  units: MapUnit[]; level: Level; hasSport: boolean; sportName: string; q: string; setQ: (q: string) => void; sort: Sort;
  setSort: (s: Sort) => void; all: boolean; setAll: (x: boolean) => void; districtName: Record<string, string>; onCsv: () => void;
  linkTo: (p: string) => string;
}) {
  const isM = level === 'm';
  const ranked = sortedUnits(units, sort, hasSport);
  const term = lowerBg(q.trim());
  const hits = term ? ranked.filter((u) => lowerBg(u.name).includes(term)) : ranked;
  const shown = all || term ? hits : hits.slice(0, 10);
  const mx = Math.max(1, ...units.map((u) => u.clubs));
  const th = (k: Sort, label: string, cls = '') => (
    <th className={'r ' + cls} aria-sort={sort === k ? 'descending' : 'none'} style={k === 'clubs' ? { width: '34%', textAlign: 'left' } : undefined}>
      <button type="button" className={'sortbtn' + (sort === k ? ' on' : '')} onClick={() => setSort(k)}>
        {label + (sort === k ? ' ↓' : '')}
      </button>
    </th>
  );
  const pos = new Map(ranked.map((u, i) => [u.code, i + 1]));
  return (
    <Card title={(isM ? 'Общини' : 'Области') + (hasSport ? ' · ' + sportName : '')}
      right={<>
        <SearchInput placeholder={isM ? 'Търси община' : 'Търси област'} value={q} onChange={setQ} />
        <ExportButtons onCsv={onCsv} table />
      </>}>
      {term && hits.length === 0 ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, alignItems: 'flex-start' }}>
          <Empty>Няма {isM ? 'община' : 'област'}, която съдържа „{q.trim()}“.</Empty>
          <button type="button" className="lnk" onClick={() => setQ('')}>
            Изчисти търсенето
          </button>
        </div>
      ) : (
        <div className="tscroll">
          <table className="tbl">
            <thead>
              <tr>
                <th className="hide-sm" style={{ width: 36 }}>№</th>
                <th>{isM ? 'Община' : 'Област'}</th>
                {isM && <th className="hide-sm">Област</th>}
                {th('clubs', 'Клубове')}
                {!hasSport && th('sports', 'Спортове', 'hide-sm')}
                {th('change', 'Изменение')}
              </tr>
            </thead>
            <tbody>
              {shown.map((u) => {
                const d = u.clubs - u.clubs_b;
                return (
                  <tr key={u.code}>
                    <td className="hide-sm num" style={{ color: '#5b6270' }}>{pos.get(u.code)}</td>
                    <td style={{ fontWeight: 600 }}>
                      <Link className="nm lk" style={{ fontWeight: 600 }} to={linkTo(isM ? `/obshtina/${u.code}` : `/oblast/${u.code}`)}>
                        {u.name}
                      </Link>
                    </td>
                    {isM && <td className="hide-sm" style={{ color: '#5b6270' }}>{districtName[u.district ?? '']}</td>}
                    <td>
                      <div className="tbar">
                        <span className="track"><span style={{ width: (u.clubs / mx) * 100 + '%' }} /></span>
                        <span className="v">{fmt(u.clubs)}</span>
                      </div>
                    </td>
                    {!hasSport && <td className="r num hide-sm">{fmt(u.sports ?? 0)}</td>}
                    <td className="r num" style={{ fontWeight: 600, color: dcol(d) }}>{sgn(d)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {!term && hits.length > 10 && (
        <CollapseButton expanded={all} onToggle={() => setAll(!all)} more={'Покажи всички ' + hits.length} less="Покажи първите 10" />
      )}
    </Card>
  );
}
