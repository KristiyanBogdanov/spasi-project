import { useQuery } from '@tanstack/react-query';
import { Link, Outlet } from 'react-router';
import { getJson, type Meta } from '../api/client';
import { sofiaDate, vlab } from '../lib/format';

const CHEV = (
  <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
    <path d="M3 4.5l3 3 3-3" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

function Header({ meta }: { meta?: Meta }) {
  const v = meta?.default_v ?? '';
  const b = v ? meta?.default_b_for[v] ?? '' : '';
  return (
    <header className="hdr">
      <div className="hdr-in">
        <Link className="wordmark" to="/">
          SportAtlas <span>BG</span>
        </Link>
        <nav className="nav" aria-label="Основна навигация">
          <Link to="/" aria-current="page">Карта</Link>
          <Link to="/sportove">Спортове</Link>
          <Link to="/dinamika">Динамика</Link>
        </nav>
        <div className="pills">
          <button type="button" className="pill" aria-haspopup="dialog" aria-expanded="false">
            <span className="pl">Данни към</span>
            <span className="pl-sm">Към</span>
            <span className="pv">{v ? vlab(v) : '…'}</span>
            {CHEV}
          </button>
          <button type="button" className="pill" aria-haspopup="dialog" aria-expanded="false">
            <span className="pl">Сравнение с</span>
            <span className="pl-sm">Спрямо</span>
            <span className="pv">{b ? vlab(b) : '…'}</span>
            {CHEV}
          </button>
        </div>
      </div>
    </header>
  );
}

function Footer({ meta }: { meta?: Meta }) {
  const s = meta?.sources;
  const checked = sofiaDate(s?.last_checked_at);
  const licence = s?.terms_of_use_name?.match(/\(([^)]+)\)/)?.[1] ?? 'CC0';
  // meta stores these as display dates ("31.12.2024"), spec §6.2
  const bAsOf = s?.boundaries_as_of ?? '';
  const eAsOf = s?.ekatte_as_of ?? '';
  return (
    <footer className="ftr">
      <div className="ftr-in">
        <div>
          <span className="ftr-h">Данни</span>
          <span>
            <a href="https://data.egov.bg/data/view/c922915a-3b2b-41ef-9dcc-a4d72c2263e7">Регистър на спортните клубове</a>, Министерство на
            младежта и спорта, data.egov.bg, условия за повторно използване{' '}
            <a href="https://creativecommons.org/publicdomain/zero/1.0/deed.bg">{licence}</a>.{checked ? ` Последна проверка: ${checked}.` : ''}
          </span>
        </div>
        <div>
          <span className="ftr-h">Географски данни</span>
          <span>
            НСИ — <a href="https://www.nsi.bg/nrnm">Национален регистър на населените места</a>. Административни граници: версия{' '}
            {s?.boundaries_version ?? ''}, към {bAsOf} г. ЕКАТТЕ: към {eAsOf} г.
          </span>
        </div>
        <div>
          <span className="ftr-h">Код</span>
          <span>
            <a href="https://github.com/KristiyanBogdanov/spasi-project">Изходен код в GitHub</a> · лиценз MIT.
          </span>
        </div>
      </div>
    </footer>
  );
}

export function Layout() {
  const { data: meta } = useQuery({ queryKey: ['meta'], queryFn: () => getJson<Meta>('meta') });
  return (
    <div className="page">
      <Header meta={meta} />
      <Outlet />
      <Footer meta={meta} />
    </div>
  );
}
