import { useQuery, useQueryClient } from '@tanstack/react-query';
import { createContext, useContext, useEffect, useRef, useState } from 'react';
import { Link, Outlet, useLocation, useNavigationType } from 'react-router';
import { ApiFailure, getJson, type Meta, type Status } from '../api/client';
import { chipLabel, sofiaDate, vlab } from '../lib/format';
import { defaultBaseIndex } from '../lib/versions';
import { useLinkTo, useMeta, useVersions, type Versions } from './state';

const VersionsCtx = createContext<Versions | null>(null);

/** Versions of the current page; screens are rendered only after /api/meta has loaded. */
export function useV(): Versions {
  const ctx = useContext(VersionsCtx);
  if (!ctx) throw new Error('versions not ready');
  return ctx;
}

const CHEV = (
  <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
    <path d="M3 4.5l3 3 3-3" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

type PanelMode = '' | 'v' | 'b';

function VersionPanel({ mode, vs, onClose }: { mode: 'v' | 'b'; vs: Versions; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // focus moves into the panel (spec §13): the selected chip
    const el = ref.current?.querySelector<HTMLButtonElement>('button[aria-pressed="true"]') ?? ref.current?.querySelector('button');
    el?.focus();
  }, [mode]);
  const { versions, iv, ib } = vs;
  const lastYear = Math.max(new Date().getFullYear(), +versions[versions.length - 1].label.slice(0, 4));
  const years: number[] = [];
  for (let y = 2019; y <= lastYear; y += 1) years.push(y);
  const cur = mode === 'b' ? ib : iv;
  const title = mode === 'b' ? 'Сравнение с' : 'Версия на регистъра';
  return (
    <div className="vpanel" role="dialog" aria-label={title} ref={ref}>
      <div className="vpanel-in">
        <div className="vpanel-main">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            <span className="vpanel-title">{title}</span>
            <span className="vpanel-hint">
              {mode === 'b'
                ? 'Измененията на всички екрани се изчисляват спрямо тази версия.'
                : 'Всички екрани показват данните към тази версия.'}
            </span>
          </div>
          <div className="vgrid">
            {years.map((y) => {
              const chips = versions.map((x, i) => ({ x, i })).filter(({ x }) => x.label.startsWith(String(y)));
              return (
                <YearRow key={y} year={y}>
                  {chips.length === 0 && <span className="none">няма публикувани версии</span>}
                  {chips.map(({ x, i }) => {
                    const on = i === cur;
                    const disabled = mode === 'b' && i >= iv && !(iv === 0 && i === 0);
                    const other = mode === 'b' ? i === iv : i === ib;
                    const cls = 'chip' + (on ? ' on' : '') + (other && !on ? ' other' : '');
                    return (
                      <button
                        key={x.label}
                        type="button"
                        className={cls}
                        aria-pressed={on}
                        aria-disabled={disabled || undefined}
                        title={vlab(x.label) + (other ? (mode === 'b' ? ' — избраната версия' : ' — версия за сравнение') : '')}
                        onClick={() => {
                          if (disabled) return;
                          if (mode === 'b') vs.setB(x.label);
                          else vs.setV(x.label);
                        }}
                      >
                        {chipLabel(x.label)}
                      </button>
                    );
                  })}
                </YearRow>
              );
            })}
          </div>
        </div>
        <div className="vpanel-side">
          <div className="vlegend">
            <span>
              <span className="sw-fill" />
              избрана
            </span>
            <span>
              <span className="sw-dash" />
              {mode === 'v' ? 'версия за сравнение' : 'данни към'}
            </span>
          </div>
          <div className="vbtns">
            {mode === 'v' && !vs.isLatest && (
              <button type="button" className="btn-ghost" onClick={() => vs.setV(versions[versions.length - 1].label)}>
                Последна версия
              </button>
            )}
            {mode === 'b' && !vs.isDefaultB && (
              <button type="button" className="btn-ghost" onClick={() => vs.setB(versions[defaultBaseIndex(versions, iv)].label)}>
                Година по-рано
              </button>
            )}
            <button type="button" className="btn-done" onClick={onClose}>
              Готово
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function YearRow({ year, children }: { year: number; children: React.ReactNode }) {
  return (
    <>
      <span className="vyear">{year}</span>
      <div className="vchips">{children}</div>
    </>
  );
}

function Header({ vs }: { vs: Versions | null }) {
  const [open, setOpen] = useState<PanelMode>('');
  const hdrRef = useRef<HTMLElement>(null);
  const location = useLocation();
  const linkTo = useLinkTo();
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen('');
        hdrRef.current?.querySelector<HTMLButtonElement>(`[data-pill="${open}"]`)?.focus();
      }
    };
    const onDown = (e: MouseEvent) => {
      if (hdrRef.current && !hdrRef.current.contains(e.target as Node)) setOpen('');
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onDown);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onDown);
    };
  }, [open]);
  const path = location.pathname;
  const section = path.startsWith('/sport') ? 'sports' : path.startsWith('/dinamika') ? 'dyn' : path === '/' || path.startsWith('/obshtina') || path.startsWith('/oblast') ? 'map' : '';
  const nav: [string, string, string][] = [
    ['map', 'Карта', '/'],
    ['sports', 'Спортове', '/sportove'],
    ['dyn', 'Динамика', '/dinamika'],
  ];
  const pill = (mode: 'v' | 'b', label: string, short: string, value: string, changed: boolean) => (
    <button
      type="button"
      data-pill={mode}
      className={'pill' + (changed ? ' changed' : '')}
      aria-haspopup="dialog"
      aria-expanded={open === mode}
      disabled={!vs}
      onClick={() => setOpen(open === mode ? '' : mode)}
    >
      <span className="pl">{label}</span>
      <span className="pl-sm">{short}</span>
      <span className="pv">{value}</span>
      {CHEV}
    </button>
  );
  return (
    <header className="hdr" ref={hdrRef}>
      <div className="hdr-in">
        <Link className="wordmark" to={linkTo('/')}>
          SportAtlas <span>BG</span>
        </Link>
        <nav className="nav" aria-label="Основна навигация">
          {nav.map(([id, label, to]) => (
            <Link key={id} to={linkTo(to)} aria-current={section === id ? 'page' : undefined}>
              {label}
            </Link>
          ))}
        </nav>
        <div className="pills">
          {pill('v', 'Данни към', 'Към', vs ? vlab(vs.v) : '…', !!vs && !vs.isLatest)}
          {pill('b', 'Сравнение с', 'Спрямо', vs ? vlab(vs.b) : '…', !!vs && !vs.isDefaultB)}
        </div>
      </div>
      {open && vs && <VersionPanel mode={open} vs={vs} onClose={() => setOpen('')} />}
    </header>
  );
}

function Footer({ meta }: { meta?: Meta }) {
  const s = meta?.sources;
  const checked = sofiaDate(s?.last_checked_at);
  const licence = s?.terms_of_use_name?.match(/\(([^)]+)\)/)?.[1] ?? 'CC0';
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
            НСИ — <a href="https://www.nsi.bg/nrnm">Национален регистър на населените места</a>.
            {s?.boundaries_version ? ` Административни граници: версия ${s.boundaries_version}, към ${s.boundaries_as_of} г.` : ''}
            {s?.ekatte_as_of ? ` ЕКАТТЕ: към ${s.ekatte_as_of} г.` : ''}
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

function Preparing({ status }: { status?: Status }) {
  const failed = status?.state === 'failed';
  const p = status?.progress;
  return (
    <main className="main">
      <div className="h1wrap">
        <h1 className="h1">Подготвяме данните</h1>
        <p className="h1sub">Първото зареждане изтегля всички версии на регистъра и отнема няколко минути.</p>
        {failed ? (
          <p className="h1sub" role="status">
            Зареждането не успя. Опитайте отново по-късно.
          </p>
        ) : (
          p &&
          p.step === 'download' &&
          p.total > 0 && (
            <p className="h1sub num" role="status">
              Изтеглени {p.done} от {p.total} файла
            </p>
          )
        )}
      </div>
    </main>
  );
}

const SCROLL_KEY = 'sportatlas-scroll';

function readScroll(): Record<string, number> {
  try {
    return JSON.parse(sessionStorage.getItem(SCROLL_KEY) ?? '{}');
  } catch {
    return {};
  }
}

/**
 * Scroll handling (FIX_SPEC_1 A6): a new page (path change by link) starts at the top; back/forward restores the
 * position saved for that history entry once the page is tall enough (≤ 1 s); query-only changes keep the position.
 */
function ScrollManager() {
  const location = useLocation();
  const navType = useNavigationType();
  const keyRef = useRef(location.key);
  const pathRef = useRef(location.pathname);
  useEffect(() => {
    if ('scrollRestoration' in window.history) window.history.scrollRestoration = 'manual';
    let t = 0;
    const onScroll = () => {
      window.clearTimeout(t);
      t = window.setTimeout(() => {
        const all = readScroll();
        all[keyRef.current] = window.scrollY;
        try {
          sessionStorage.setItem(SCROLL_KEY, JSON.stringify(all));
        } catch {
          /* storage full or disabled */
        }
      }, 80);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);
  useEffect(() => {
    const pathChanged = location.pathname !== pathRef.current;
    keyRef.current = location.key;
    pathRef.current = location.pathname;
    if (!pathChanged) return;
    if (navType !== 'POP') {
      window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior });
      return;
    }
    const target = readScroll()[location.key];
    if (target === undefined) {
      window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior });
      return;
    }
    const start = performance.now();
    let raf = 0;
    const tryRestore = () => {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      if (max >= target || performance.now() - start > 1000) {
        window.scrollTo({ top: Math.min(target, Math.max(0, max)), behavior: 'instant' as ScrollBehavior });
        return;
      }
      raf = requestAnimationFrame(tryRestore);
    };
    raf = requestAnimationFrame(tryRestore);
    return () => cancelAnimationFrame(raf);
  }, [location.key, location.pathname, navType]);
  return null;
}

export function Layout() {
  const metaQ = useMeta();
  const qc = useQueryClient();
  const notReady = metaQ.error instanceof ApiFailure && metaQ.error.status === 503;
  const statusQ = useQuery({
    queryKey: ['status'],
    queryFn: () => getJson<Status>('status'),
    enabled: notReady,
    refetchInterval: notReady ? 5000 : false,
  });
  useEffect(() => {
    if (notReady && statusQ.data?.state === 'ready') qc.invalidateQueries();
  }, [notReady, statusQ.data?.state, qc]);
  const vs = useVersions(metaQ.data);
  let body: React.ReactNode;
  if (notReady) body = <Preparing status={statusQ.data} />;
  else if (metaQ.isError)
    body = (
      <main className="main">
        <div className="card-error">
          <p className="empty">Данните не можаха да се заредят.</p>
          <button type="button" className="btn-ghost" onClick={() => metaQ.refetch()}>
            Опитай отново
          </button>
        </div>
      </main>
    );
  else if (!vs) body = <main className="main" aria-busy="true" />;
  else
    body = (
      <VersionsCtx.Provider value={vs}>
        <Outlet />
      </VersionsCtx.Provider>
    );
  return (
    <div className="page">
      <ScrollManager />
      <Header vs={vs} />
      {body}
      <Footer meta={metaQ.data} />
    </div>
  );
}
