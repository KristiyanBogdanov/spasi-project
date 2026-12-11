// Screen 2 · Профил на община / област (spec §12.2, A.2–A.4; design boards 2, „Профил · сравнение…“, „Профил · добавяне…“).
import { useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useParams } from 'react-router';
import { apiUrl, getJson } from '../api/client';
import { useMapData, usePlace, type ClubList, type Place } from '../api/hooks';
import { useV } from '../app/Layout';
import { useLinkTo, useParam } from '../app/state';
import { breakGraphic, buildTrendOption, TrendChart, useIsPhone, type TrendSpec } from '../charts/TrendLine';
import {
  CollapseButton,  Card, CardError, Crumbs, DivergingList, Empty, ExportButtons, NativeSelect, RankList, SearchInput, Skeleton, SkeletonCard, splitChanges,
  type DivRow,
} from '../components/ui';
import { downloadCsv, downloadUrl } from '../lib/csv';
import { clubsWord, dcol, fmt, lowerBg, pct, sgn, vlab } from '../lib/format';
import { echartsBody, exportPng } from '../lib/png';
import { divergingListBody, rankListBody } from '../lib/pngLists';
import { fileName, filePart } from '../lib/translit';
import { from2021Index } from '../lib/versions';
import { NotFound } from './NotFound';
import { TimeTable, useChartTableView, ViewSwitch } from '../components/TimeTable';
import { trendTable } from '../charts/timeTables';

export const CMP_COLORS = ['#1d4ed8', '#c2417a', '#7c3aed'];

export function PlaceProfile({ kind }: { kind: 'municipality' | 'district' }) {
  const { code = '' } = useParams();
  const vs = useV();
  const { v, b, meta, versions, iv, ib } = vs;
  const linkTo = useLinkTo();
  const isM = kind === 'municipality';
  const [cmpP, setCmp] = useParam('cmp', '');
  const validCodes = useMemo(() => new Set((isM ? meta.municipalities : meta.districts).map((x) => x.code)), [isM, meta]);
  const cmp = cmpP.split(',').filter((c) => c && c !== code && validCodes.has(c)).filter((c, i, a) => a.indexOf(c) === i).slice(0, 2);
  const codes = [code, ...cmp];
  const q0 = usePlace(codes[0], v, b);
  const q1 = usePlace(codes[1] ?? '', v, b, codes.length > 1);
  const q2 = usePlace(codes[2] ?? '', v, b, codes.length > 2);
  const queries = [q0, q1, q2].slice(0, codes.length);
  if (!validCodes.has(code)) return <NotFound />;
  const places = queries.map((x) => x.data).filter((p): p is Place => !!p && codes.includes(p.code));
  const ready = places.length === codes.length && places.every((p, k) => p.code === codes[k]);
  const first = q0.data && q0.data.code === code ? q0.data : null;
  const title = (isM ? 'Община ' : 'Област ') + (first?.name ?? (isM ? meta.municipalities.find((m) => m.code === code)?.name : meta.districts.find((d) => d.code === code)?.name) ?? '');
  const dName = (c: string) => meta.districts.find((d) => d.code === c)?.name ?? '';
  const crumbs = isM
    ? [{ label: 'Карта', to: linkTo('/') }, ...(first?.district ? [{ label: 'Област ' + first.district.name, to: linkTo('/oblast/' + first.district.code) }] : []), { label: title }]
    : [{ label: 'Карта', to: linkTo('/') }, { label: title }];
  const removePlace = (c: string) => setCmp(cmp.filter((x) => x !== c).join(','));
  const addPlace = (c: string) => setCmp([...cmp, c].join(','));
  return (
    <main className="main">
      <Crumbs items={crumbs} />
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px 24px', alignItems: 'flex-end', justifyContent: 'space-between', position: 'relative', zIndex: 5 }}>
        <h1 className="h1">{title}</h1>
        {codes.length < 3 && <AddPlace isM={isM} codes={codes} onAdd={addPlace} v={v} b={b} firstDistrict={first?.district?.code ?? (isM ? '' : code)} />}
      </div>
      {queries.some((x) => x.isError) ? (
        <Card title="Показатели"><CardError onRetry={() => queries.forEach((x) => x.refetch())} /></Card>
      ) : ready ? (
        <>
          <Indicators places={places} isM={isM} b={b} v={v} onRemove={removePlace} dName={dName} />
          <TimeCard places={places} versions={versions} iv={iv} ib={ib} v={v} b={b} />
          <SportsCards place={places[0]} comparing={places.length > 1} title={title} v={v} b={b} />
          <ClubsTable code={code} isM={isM} title={title} v={v} place={places[0]} />
        </>
      ) : (
        <>
          <SkeletonCard h={180} />
          <SkeletonCard h={240} />
        </>
      )}
    </main>
  );
}

function AddPlace({ isM, codes, onAdd, v, b, firstDistrict }: { isM: boolean; codes: string[]; onAdd: (c: string) => void; v: string; b: string; firstDistrict: string }) {
  const { meta } = useV();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const box = useRef<HTMLDivElement>(null);
  const units = useMapData(v, b, isM ? 'm' : 'd', '');
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && close();
    const onDown = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && close();
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onDown);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onDown);
    };
  });
  const close = () => {
    setOpen(false);
    setQ('');
  };
  const clubs = Object.fromEntries((units.data?.units ?? []).map((u) => [u.code, u.clubs]));
  const dName = Object.fromEntries(meta.districts.map((d) => [d.code, d.name]));
  const term = lowerBg(q.trim());
  const pool = (isM ? meta.municipalities : meta.districts.map((d) => ({ ...d, district: d.code }))).filter((x) => !codes.includes(x.code));
  const sugg = term
    ? pool.filter((x) => lowerBg(x.name).includes(term)).sort((x, y) => x.name.localeCompare(y.name, 'bg'))
    : (isM ? pool.filter((x) => x.district === firstDistrict) : pool).sort((x, y) => (clubs[y.code] ?? 0) - (clubs[x.code] ?? 0) || x.name.localeCompare(y.name, 'bg'));
  const munisIn = (d: string) => meta.municipalities.filter((m) => m.district === d).length;
  return (
    <div ref={box} style={{ position: 'relative' }}>
      <button type="button" className="btn-ghost" style={{ height: 40, padding: '0 16px' }} aria-expanded={open} onClick={() => (open ? close() : setOpen(true))}>
        {isM ? '+ Сравни с община' : '+ Сравни с област'}
      </button>
      {open && (
        <div role="dialog" aria-label={isM ? 'Добави община за сравнение' : 'Добави област за сравнение'} className="addpop">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ fontSize: 15, fontWeight: 600 }}>{isM ? 'Добави община' : 'Добави област'}</span>
            <button type="button" aria-label="Затвори" onClick={close} style={{ border: 0, background: 'transparent', fontSize: 18, color: '#5b6270', cursor: 'pointer' }}>×</button>
          </div>
          <SearchInput placeholder={isM ? 'Име на община' : 'Име на област'} value={q} onChange={setQ} width="100%" autoFocus />
          <div style={{ display: 'flex', flexDirection: 'column' }}>
            {sugg.slice(0, 8).map((x) => (
              <button key={x.code} type="button" className="opt" onClick={() => { onAdd(x.code); close(); }}>
                <span style={{ fontWeight: 600 }}>{x.name}</span>
                <span style={{ color: '#5b6270', fontSize: 13 }}>
                  {isM ? 'Област ' + dName[x.district] : munisIn(x.code) + ' общини'} · {fmt(clubs[x.code] ?? 0)} {clubsWord(clubs[x.code] ?? 0)}
                </span>
              </button>
            ))}
          </div>
          <span style={{ fontSize: 13, color: '#5b6270' }}>
            {codes.length === 2 ? (isM ? 'Можете да добавите още една община.' : 'Можете да добавите още една област.') : isM ? 'Можете да сравните до 3 общини.' : 'Можете да сравните до 3 области.'}
          </span>
        </div>
      )}
    </div>
  );
}

function changeText(cur: number, base: number): string {
  const p = pct(base, cur);
  return sgn(cur - base) + (p ? ` (${p})` : '');
}

function Indicators({ places, isM, b, v, onRemove, dName }: { places: Place[]; isM: boolean; b: string; v: string; onRemove: (c: string) => void; dName: (c: string) => string }) {
  const refs: { name: string; clubs: number; clubs_b: number; sports: number }[] = [];
  if (isM) {
    const seen: string[] = [];
    for (const p of places) {
      const d = p.district_totals!;
      if (seen.includes(d.code)) continue;
      seen.push(d.code);
      refs.push({ name: 'Област ' + dName(d.code), clubs: d.clubs, clubs_b: d.clubs_b, sports: d.sports });
    }
  }
  const nat = places[0].national;
  refs.push({ name: 'България', clubs: nat.clubs, clubs_b: nat.clubs_b, sports: nat.sports });
  const cols = [...places.map((p) => ({ name: p.name, clubs: p.clubs, clubs_b: p.clubs_b, sports: p.sports, rank: String(p.rank), place: true, code: p.code })),
    ...refs.map((r) => ({ ...r, rank: '', place: false, code: '' }))];
  const cell = (place: boolean) => ({ fontWeight: place ? 700 : 500, color: place ? '#14171f' : '#2b303b' });
  const onCsv = () => {
    const header = ['показател', ...cols.map((c) => c.name)];
    const rows = [
      ['клубове', ...cols.map((c) => c.clubs)],
      ['клубове_' + b, ...cols.map((c) => c.clubs_b)],
      ['изменение', ...cols.map((c) => c.clubs - c.clubs_b)],
      ['изменение_%', ...cols.map((c) => (c.clubs_b >= 10 ? Math.round(((c.clubs - c.clubs_b) / c.clubs_b) * 1000) / 10 : null))],
      ['спортове', ...cols.map((c) => c.sports)],
      ['място', ...cols.map((c) => (c.place ? Number(c.rank) : null))],
    ];
    downloadCsv(fileName(['pokazateli', ...places.map((p) => filePart(p.name))], v, 'csv', b), header, rows);
  };
  return (
    <Card title="Показатели" right={<ExportButtons onCsv={onCsv} table />}>
      <div className="tscroll">
        <table className="tbl ind" style={{ fontSize: 15, minWidth: 620 }}>
          <thead>
            <tr>
              <th style={{ width: '26%' }} />
              {cols.map((c, k) => (
                <th key={c.name + k} className="r" style={{ fontWeight: c.place ? 600 : 500, color: c.place ? '#14171f' : '#5b6270', whiteSpace: 'nowrap', fontSize: 14 }}>
                  {c.name}
                  {c.place && k > 0 && (
                    <button type="button" aria-label="Премахни от сравнението" onClick={() => onRemove(c.code)}
                      style={{ border: 0, background: 'transparent', color: '#5b6270', cursor: 'pointer', padding: '0 0 0 4px', fontSize: 15 }}>
                      ×
                    </button>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr><td className="lab">Клубове</td>{cols.map((c, k) => <td key={k} className="r num" style={cell(c.place)}>{fmt(c.clubs)}</td>)}</tr>
            <tr><td className="lab">Изменение</td>{cols.map((c, k) => <td key={k} className="r num" style={{ ...cell(c.place), color: dcol(c.clubs - c.clubs_b) }}>{changeText(c.clubs, c.clubs_b)}</td>)}</tr>
            <tr><td className="lab">Спортове</td>{cols.map((c, k) => <td key={k} className="r num" style={cell(c.place)}>{fmt(c.sports)}</td>)}</tr>
            <tr><td className="lab">Място по брой клубове</td>{cols.map((c, k) => <td key={k} className="r num" style={cell(c.place)}>{c.rank}</td>)}</tr>
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function TimeCard({ places, versions, iv, ib, v, b }: { places: Place[]; versions: import('../api/client').VersionInfo[]; iv: number; ib: number; v: string; b: string }) {
  const phone = useIsPhone();
  const from = from2021Index(versions);
  const label = 'Брой клубове във всяка версия на регистъра';
  const series = places.map((p, k) => ({ name: p.name, color: CMP_COLORS[k], values: p.series.map((s) => s.clubs) }));
  const single: TrendSpec = useMemo(() => ({ versions, series: series.slice(0, 1), iv, ib, from, zoom: true, marks: true, window: true, fillBand: false,
    compact: phone, leftAxis: phone ? 44 : 56, ariaLabel: label }), [versions, places, iv, ib, from, phone]); // eslint-disable-line react-hooks/exhaustive-deps
  const multiples: TrendSpec[] = useMemo(() => series.map((s) => ({ versions, series: [s], iv, ib, from, zoom: true, marks: false, window: true, fillBand: false,
    compact: true, leftAxis: 48, ariaLabel: label + ': ' + s.name })), [versions, places, iv, ib, from]); // eslint-disable-line react-hooks/exhaustive-deps
  const names = places.map((p) => (p.kind === 'municipality' ? 'Община ' : 'Област ') + p.name);
  const onCsv = () =>
    downloadCsv(fileName(['klubove-vav-vremeto', ...places.map((p) => filePart(p.name))], v, 'csv'), ['версия', 'дата', ...places.map((p) => p.name)],
      versions.map((x, i) => [x.label, x.as_of, ...series.map((s) => s.values[i])]));
  const onPng = async () => {
    if (places.length === 1) {
      await exportPng({ title: 'Клубове във времето', subtitle: names[0] + ' · данни към ' + vlab(v) + ' · спрямо ' + vlab(b), versionDisplay: vlab(v),
        filename: fileName(['klubove-vav-vremeto', filePart(places[0].name)], v, 'png'),
        body: () => echartsBody(buildTrendOption({ ...single, compact: false, leftAxis: 56 }, 1120, Math.round(1120 * 260 / 1152)), Math.round(1120 * 260 / 1152), undefined,
          (c) => ({ graphic: breakGraphic(c, versions, from) })) });
    } else {
      // small multiples: one chart per place, stacked, with the coloured header drawn in the chart area
      await exportPng({ title: 'Клубове във времето', subtitle: names.join(' · ') + ' · данни към ' + vlab(v), versionDisplay: vlab(v),
        filename: fileName(['klubove-vav-vremeto', ...places.map((p) => filePart(p.name))], v, 'png'),
        legend: { items: places.map((p, k) => ({ label: p.name, color: CMP_COLORS[k] })) },
        body: async () => {
          const parts = await Promise.all(multiples.map((m) => echartsBody(buildTrendOption({ ...m, compact: false }, 1120, 230), 230, undefined,
            (c) => ({ graphic: breakGraphic(c, versions, from) }))));
          const c = document.createElement('canvas');
          c.width = parts[0].width;
          c.height = parts.reduce((s, p) => s + p.height, 0);
          let y = 0;
          for (const p of parts) {
            c.getContext('2d')!.drawImage(p, 0, y);
            y += p.height;
          }
          return c;
        } });
    }
  };
  const group = useMemo(() => 'sm-' + places.map((p) => p.code).join('-'), [places]);
  const tv = useChartTableView();
  return (
    <Card title="Клубове във времето" right={<><ViewSwitch view={tv.view} onChange={tv.setView} /><ExportButtons onPng={onPng} onCsv={onCsv} /></>}>
      {tv.view === 'table' ? (
        <TimeTable caption="Клубове във времето" maxHeight={tv.height} iv={iv} ib={ib}
          data={trendTable(versions, series, from, 'Клубове')} />
      ) : places.length === 1 ? (
        <div ref={tv.chartRef}>
          <TrendChart spec={single} aspect={phone ? [600, 340] : [1152, 260]} />
        </div>
      ) : (
        <div ref={tv.chartRef} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(300px, 100%), 1fr))', gap: '20px 24px' }}>
          {multiples.map((m, k) => (
            <div key={places[k].code} style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 }}>
              <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
                <span style={{ width: 10, height: 10, borderRadius: '50%', background: CMP_COLORS[k], alignSelf: 'center' }} />
                <span style={{ fontSize: 15, fontWeight: 600 }}>{places[k].name}</span>
                <span className="num" style={{ fontSize: 14, color: '#5b6270' }}>{fmt(places[k].clubs)}</span>
              </div>
              <TrendChart spec={m} aspect={[600, 330]} group={group} />
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function SportsCards({ place, comparing, title, v, b }: { place: Place; comparing: boolean; title: string; v: string; b: string }) {
  const { meta } = useV();
  const [all, setAll] = useState(false);
  const [allChg, setAllChg] = useState(false);
  const bySlug = Object.fromEntries(meta.sports.map((s) => [s.slug, s]));
  const present = place.by_sport.filter((x) => x.clubs > 0);
  const rows = present.map((x) => ({ key: x.slug, name: bySlug[x.slug]?.short ?? x.slug, value: x.clubs, tip: (bySlug[x.slug]?.name ?? x.slug) + ': ' + fmt(x.clubs) }));
  const shown = all ? rows : rows.slice(0, 10);
  const nat = Object.fromEntries(meta.sports.map((s, k) => [s.slug, meta.sports.length - k])); // meta.sports is ordered by national size
  const changes: DivRow[] = place.by_sport.map((x) => ({ key: x.slug, name: bySlug[x.slug]?.short ?? x.slug, d: x.clubs - x.clubs_b, w: nat[x.slug] ?? 0,
    tip: (bySlug[x.slug]?.name ?? x.slug) + ': ' + fmt(x.clubs_b) + ' → ' + fmt(x.clubs) }));
  const { up, down } = splitChanges(changes); // all changed sports: CSV and PNG
  const capped = splitChanges(changes, 8, 8); // FIX_SPEC_1 A4: 8 increases + 8 decreases on screen
  const moreChg = up.length > 8 || down.length > 8;
  const sub = comparing ? title : undefined;
  const placePart = filePart(place.name);
  const rankPng = () => exportPng({ title: 'Клубове по спорт', subtitle: title + ' · данни към ' + vlab(v), versionDisplay: vlab(v),
    filename: fileName(['klubove-po-sport', placePart], v, 'png'), body: async () => rankListBody(rows, 170) });
  const rankCsv = () => downloadCsv(fileName(['klubove-po-sport', placePart], v, 'csv'), ['име', 'клубове'],
    present.map((x) => [bySlug[x.slug]?.name ?? x.slug, x.clubs]));
  const divPng = () => exportPng({ title: 'Изменение по спорт', subtitle: title + ' · данни към ' + vlab(v) + ' · спрямо ' + vlab(b), versionDisplay: vlab(v),
    filename: fileName(['izmenenie-po-sport', placePart], v, 'png'), body: async () => divergingListBody(up, down, 170) });
  const divCsv = () => downloadCsv(fileName(['izmenenie-po-sport', placePart], v, 'csv', b), ['име', b, v, 'изменение'],
    [...up, ...down].map((r) => {
      const x = place.by_sport.find((s) => s.slug === r.key)!;
      return [bySlug[r.key]?.name ?? r.key, x.clubs_b, x.clubs, x.clubs - x.clubs_b];
    }));
  return (
    <div className="grid2" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(460px, 100%), 1fr))' }}>
      <Card title="Клубове по спорт" sub={sub} right={<ExportButtons onPng={rows.length ? rankPng : undefined} onCsv={rankCsv} />}>
        {rows.length ? <RankList rows={shown} labelW={170} /> : <Empty>Няма вписани клубове.</Empty>}
        {rows.length > 10 && (
          <CollapseButton expanded={all} onToggle={() => setAll(!all)} more={`Всички ${rows.length} спорта`} less="Покажи по-малко" />
        )}
      </Card>
      <Card title="Изменение по спорт" sub={sub} right={<ExportButtons onPng={up.length + down.length ? divPng : undefined} onCsv={divCsv} />}>
        {up.length + down.length ? (
          <DivergingList up={allChg ? up : capped.up} down={allChg ? down : capped.down} labelW={170} />
        ) : <Empty>Няма изменение в броя клубове по спортове.</Empty>}
        {moreChg && (
          <CollapseButton expanded={allChg} onToggle={() => setAllChg(!allChg)} more="Покажи всички" less="Покажи по-малко" />
        )}
      </Card>
    </div>
  );
}

async function fetchAllClubs(code: string, v: string, sport: string, q: string): Promise<ClubList> {
  const first = await getJson<ClubList>(`places/${code}/clubs`, { v, sport: sport || undefined, q: q || undefined, limit: 500, offset: 0 });
  const items = [...first.items];
  while (items.length < first.total) {
    const next = await getJson<ClubList>(`places/${code}/clubs`, { v, sport: sport || undefined, q: q || undefined, limit: 500, offset: items.length });
    if (!next.items.length) break;
    items.push(...next.items);
  }
  return { ...first, items };
}

function ClubsTable({ code, isM, title, v, place }: { code: string; isM: boolean; title: string; v: string; place: Place }) {
  const { meta } = useV();
  const [sport, setSport] = useState('');
  const [q, setQ] = useState('');
  const [all, setAll] = useState(false);
  const [debounced, setDebounced] = useState('');
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 200);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => setAll(false), [sport, debounced, v, code]);
  const list = useQuery({
    queryKey: ['clubs', code, v, sport, debounced, all],
    queryFn: () => (all ? fetchAllClubs(code, v, sport, debounced) : getJson<ClubList>(`places/${code}/clubs`, { v, sport: sport || undefined, q: debounced || undefined, limit: 50 })),
    placeholderData: (prev) => prev,
  });
  const bySlug = Object.fromEntries(meta.sports.map((s) => [s.slug, s]));
  const sportOpts = [{ value: '', label: 'Всички' }, ...place.by_sport.filter((x) => x.clubs > 0).map((x) => ({ value: x.slug, label: bySlug[x.slug]?.name ?? x.slug }))];
  const onCsv = () => downloadUrl(apiUrl('clubs.csv', { v, place: code, sport: sport || undefined, q: debounced || undefined }));
  const data = list.data;
  return (
    <Card title={'Клубове в ' + title}
      right={<>
        <NativeSelect label="Спорт" value={sport} options={sportOpts} onChange={setSport} />
        <SearchInput placeholder="Търси клуб" value={q} onChange={setQ} width={200} />
        <ExportButtons onCsv={onCsv} table />
      </>}>
      {list.isError ? <CardError onRetry={() => list.refetch()} /> : !data ? <Skeleton h={300} /> : data.total === 0 ? (
        <Empty>{isM ? 'Няма клуб с това име в общината.' : 'Няма клуб с това име в областта.'}</Empty>
      ) : (
        <>
          <div className="tscroll">
            <table className="tbl clubs">
              <thead>
                <tr>
                  <th>Клуб</th>
                  <th>Спорт</th>
                  <th className="hide-sm">Федерация</th>
                  <th className="hide-sm">{isM ? 'Населено място' : 'Община'}</th>
                  <th className="r">Вписан</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((c, i) => (
                  <tr key={i}>
                    <td style={{ fontWeight: 600 }}>{c.name}</td>
                    <td>{c.sport}</td>
                    <td className="hide-sm" style={{ color: '#5b6270' }}>{c.federation}</td>
                    <td className="hide-sm" style={{ color: '#5b6270' }}>{isM ? c.settlement : c.municipality}</td>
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
