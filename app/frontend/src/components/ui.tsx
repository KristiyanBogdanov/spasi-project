// Shared components (spec §11.4). Hand-built, no component library.
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { Link } from 'react-router';
import { dcol, fmt, lowerBg, sgn } from '../lib/format';

export const DL_ICON = (
  <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true">
    <path d="M7 1.5v7.5M3.8 6l3.2 3.2L10.2 6M2 12.2h10" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

export function ExportButtons({ onPng, onCsv, table = false }: { onPng?: () => void | Promise<void>; onCsv?: () => void | Promise<void>; table?: boolean }) {
  const [busy, setBusy] = useState(false);
  const run = (fn?: () => void | Promise<void>) => async () => {
    if (!fn || busy) return;
    setBusy(true);
    try {
      await fn();
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="exports">
      {onPng && (
        <button type="button" className="btn-export" title="Изтегли графиката като изображение" onClick={run(onPng)} disabled={busy}>
          {DL_ICON}PNG
        </button>
      )}
      {onCsv && (
        <button type="button" className="btn-export" title={table ? 'Изтегли таблицата' : 'Изтегли данните'} onClick={run(onCsv)} disabled={busy}>
          {DL_ICON}CSV
        </button>
      )}
    </div>
  );
}

export function Card({ title, sub, right, children, className = '', style, as = 'section', label }: {
  title?: ReactNode; sub?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; style?: CSSProperties;
  as?: 'section' | 'aside'; label?: string;
}) {
  const Tag = as;
  return (
    <Tag className={'card ' + className} style={style} aria-label={label}>
      {(title || right) && (
        <div className="card-head">
          <div className="card-titles">
            {title && <h2 className="card-title">{title}</h2>}
            {sub && <p className="card-sub">{sub}</p>}
          </div>
          {right && <div className="card-right">{right}</div>}
        </div>
      )}
      {children}
    </Tag>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty">{children}</p>;
}

export function CardError({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="card-error">
      <Empty>Данните не можаха да се заредят.</Empty>
      <button type="button" className="btn-ghost" onClick={onRetry}>
        Опитай отново
      </button>
    </div>
  );
}

export function Skeleton({ h = 120, w = '100%' }: { h?: number | string; w?: number | string }) {
  return <div className="skel" style={{ height: h, width: w }} aria-hidden="true" />;
}

export function SkeletonCard({ h = 260 }: { h?: number }) {
  return (
    <section className="card" aria-busy="true">
      <Skeleton h={20} w="40%" />
      <Skeleton h={h} />
    </section>
  );
}

export function H1({ title, sub }: { title: ReactNode; sub?: ReactNode }) {
  return (
    <div className="h1wrap">
      <h1 className="h1">{title}</h1>
      {sub && <p className="h1sub">{sub}</p>}
    </div>
  );
}

export interface SegOption<T extends string> { id: T; label: string }

export function Segmented<T extends string>({ options, value, onChange, small = false, label }: {
  options: SegOption<T>[]; value: T; onChange: (v: T) => void; small?: boolean; label?: string;
}) {
  return (
    <div className={'seg' + (small ? ' small' : '')} role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.id} type="button" aria-pressed={o.id === value} onClick={() => onChange(o.id)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

const SEARCH_ICON = (
  <svg width="15" height="15" viewBox="0 0 16 16" aria-hidden="true">
    <circle cx="7" cy="7" r="5" fill="none" stroke="#6b7280" strokeWidth="1.6" />
    <path d="M11 11l3.5 3.5" stroke="#6b7280" strokeWidth="1.6" strokeLinecap="round" />
  </svg>
);

export function SearchInput({ placeholder, value, onChange, width = 220, autoFocus = false }: {
  placeholder: string; value: string; onChange: (v: string) => void; width?: number | string; autoFocus?: boolean;
}) {
  return (
    <label className="search" style={{ width }}>
      {SEARCH_ICON}
      <input type="search" aria-label={placeholder} placeholder={placeholder} value={value} autoFocus={autoFocus} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

export function NativeSelect({ label, value, options, onChange }: {
  label: string; value: string; options: { value: string; label: string }[]; onChange: (v: string) => void;
}) {
  return (
    <label className="select">
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

const CHEV = (
  <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
    <path d="M3 4.5l3 3 3-3" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

/** Searchable select (combobox) styled like the design's „Спорт“ select. */
export function Combo({ label, value, options, onChange, searchPlaceholder }: {
  label: string; value: string; options: { value: string; label: string; note?: string }[]; onChange: (v: string) => void;
  searchPlaceholder: string;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const listId = useId();
  const current = options.find((o) => o.value === value) ?? options[0];
  const shown = useMemo(() => {
    const t = lowerBg(q.trim());
    return t ? options.filter((o) => lowerBg(o.label).includes(t)) : options;
  }, [q, options]);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);
  useEffect(() => setActive(0), [q, open]);
  const pick = (v: string) => {
    onChange(v);
    setOpen(false);
    setQ('');
    box.current?.querySelector<HTMLButtonElement>('.combo-btn')?.focus();
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') {
      setOpen(false);
      box.current?.querySelector<HTMLButtonElement>('.combo-btn')?.focus();
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((a) => Math.min(shown.length - 1, a + 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((a) => Math.max(0, a - 1));
    } else if (e.key === 'Enter' && shown[active]) {
      e.preventDefault();
      pick(shown[active].value);
    }
  };
  return (
    <div className="select" ref={box}>
      <span id={listId + '-l'}>{label}</span>
      <button type="button" className="combo-btn" aria-haspopup="listbox" aria-expanded={open} aria-labelledby={listId + '-l ' + listId + '-v'}
        onClick={() => setOpen(!open)}>
        <span className="val" id={listId + '-v'}>{current?.label}</span>
        {CHEV}
      </button>
      {open && (
        <div className="combo-pop" onKeyDown={onKey}>
          <SearchInput placeholder={searchPlaceholder} value={q} onChange={setQ} width="100%" autoFocus />
          <ul className="combo-list" role="listbox" aria-label={label}>
            {shown.map((o, i) => (
              <li key={o.value} role="option" aria-selected={o.value === value} className={i === active ? 'active' : ''}
                onMouseEnter={() => setActive(i)} onClick={() => pick(o.value)}>
                <span>{o.label}</span>
                {o.note && <span className="n">{o.note}</span>}
              </li>
            ))}
            {shown.length === 0 && <li aria-disabled="true" style={{ cursor: 'default', color: '#5b6270' }}>Няма спорт, който съдържа „{q.trim()}“.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}

const INFO_I = (
  <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
    <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" strokeWidth="1.3" />
    <path d="M8 7.2v4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    <circle cx="8" cy="4.9" r="0.95" fill="currentColor" />
  </svg>
);

export function InfoTip({ head, text, ariaLabel }: { head: string; text: string; ariaLabel: string }) {
  // shown on hover (mouse) and focus; a click / tap pins it open, a second click / tap or an outside tap closes it.
  // A tap fires focus and click together: pinning (instead of toggling) keeps it open on the first tap (FIX_SPEC_1 A5).
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const id = useId();
  const box = useRef<HTMLSpanElement>(null);
  const close = () => {
    setOpen(false);
    setPinned(false);
  };
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && close();
    const onDown = (e: PointerEvent) => box.current && !box.current.contains(e.target as Node) && close();
    document.addEventListener('keydown', onKey);
    document.addEventListener('pointerdown', onDown);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onDown);
    };
  }, [open]);
  return (
    <span ref={box} style={{ display: 'contents' }}>
      <button type="button" className="info-btn" aria-label={ariaLabel} aria-expanded={open} aria-describedby={open ? id : undefined}
        onPointerEnter={(e) => e.pointerType === 'mouse' && setOpen(true)}
        onPointerLeave={(e) => e.pointerType === 'mouse' && !pinned && setOpen(false)}
        onFocus={() => setOpen(true)} onBlur={close}
        onClick={() => {
          if (pinned) close();
          else {
            setOpen(true);
            setPinned(true);
          }
        }}>
        {INFO_I}
      </button>
      {open && (
        <div className="tip" role="tooltip" id={id}>
          <div className="tip-head">{head}</div>
          <div className="tip-text">{text}</div>
        </div>
      )}
    </span>
  );
}

export interface TileItem { label: string; value: string; d?: number | null; dtip?: string; info?: { head: string; text: string } }

export function Tiles({ items }: { items: TileItem[] }) {
  return (
    <div className="tiles">
      {items.map((k) => (
        <div className="tile" key={k.label}>
          <div className="tile-label">
            <span>{k.label}</span>
            {k.info && <InfoTip head={k.info.head} text={k.info.text} ariaLabel="Повече за броя клубове" />}
          </div>
          <div className="tile-row">
            <span className="kv">{k.value}</span>
            {k.d !== undefined && k.d !== null && (
              <span className="kd" title={k.dtip} style={{ color: dcol(k.d) }}>
                {sgn(k.d)}
              </span>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

export interface RankRow { key: string; name: string; value: number; tip: string; to?: string }

export function RankList({ rows, labelW, max }: { rows: RankRow[]; labelW: number; max?: number }) {
  const mx = Math.max(1, max ?? Math.max(0, ...rows.map((r) => r.value)));
  return (
    <div className="blist">
      {rows.map((r) => (
        <div key={r.key} className="rrow" title={r.tip} style={{ gridTemplateColumns: `minmax(0, ${labelW}px) minmax(0, 1fr) 52px` }}>
          {r.to ? (
            <Link className="nm lk" to={r.to} style={{ fontSize: 14 }}>
              {r.name}
            </Link>
          ) : (
            <span className="lbl">{r.name}</span>
          )}
          <span className="rbar">
            <span style={{ width: Math.max(0.8, (r.value / mx) * 100) + '%' }} />
          </span>
          <span className="rval">{fmt(r.value)}</span>
        </div>
      ))}
    </div>
  );
}

export interface DivRow { key: string; name: string; d: number; tip: string; extra?: string; w?: number } // w: size, breaks ties (bigger first)

export function divScale(rows: DivRow[]) {
  const maxPos = Math.max(0, ...rows.map((r) => r.d));
  const maxNeg = Math.max(0, ...rows.map((r) => -r.d));
  return { maxPos, maxNeg };
}

function DivBar({ r, maxPos, maxNeg, labelW, extra }: { r: DivRow; maxPos: number; maxNeg: number; labelW: number; extra: boolean }) {
  const span = Math.max(1, maxPos + maxNeg);
  const zero = (maxNeg / span) * 96 + (maxNeg ? 2 : 0);
  const w = (Math.abs(r.d) / span) * 96;
  const up = r.d >= 0;
  const width = Math.max(w, r.d === 0 ? 0 : 0.8);
  return (
    <div className="drow" title={r.tip} style={{ gridTemplateColumns: `minmax(0, ${labelW}px) minmax(0, 1fr) 52px` + (extra ? ' 64px' : '') }}>
      <span className="lbl">{r.name}</span>
      <span className="dbar">
        <span className="axis" style={{ left: zero + '%' }} />
        <span className="bar" style={{ left: (up ? zero : zero - width) + '%', width: width + '%', background: up ? '#0d9488' : '#ea580c', borderRadius: up ? '0 4px 4px 0' : '4px 0 0 4px' }} />
      </span>
      <span className="rval" style={{ color: dcol(r.d) }}>
        {sgn(r.d)}
      </span>
      {extra && <span className="dx">{r.extra}</span>}
    </div>
  );
}

/** Diverging list: increases (largest first), a divider, decreases (largest decline first); one scale (spec §11.4). */
export function DivergingList({ up, down, labelW, extra = false }: { up: DivRow[]; down: DivRow[]; labelW: number; extra?: boolean }) {
  const { maxPos, maxNeg } = divScale([...up, ...down]);
  return (
    <div className="blist">
      {up.map((r) => <DivBar key={r.key} r={r} maxPos={maxPos} maxNeg={maxNeg} labelW={labelW} extra={extra} />)}
      {up.length > 0 && down.length > 0 && <div className="bdiv" role="separator" />}
      {down.map((r) => <DivBar key={r.key} r={r} maxPos={maxPos} maxNeg={maxNeg} labelW={labelW} extra={extra} />)}
    </div>
  );
}

/** Split changes into increases (desc) and decreases (largest decline first), dropping zeros. */
export function splitChanges(rows: DivRow[], nUp = Infinity, nDown = Infinity): { up: DivRow[]; down: DivRow[] } {
  const tie = (a: DivRow, b: DivRow) => (b.w ?? 0) - (a.w ?? 0) || a.name.localeCompare(b.name, 'bg');
  const up = rows.filter((r) => r.d > 0).sort((a, b) => b.d - a.d || tie(a, b)).slice(0, nUp);
  const down = rows.filter((r) => r.d < 0).sort((a, b) => a.d - b.d || tie(a, b)).slice(0, nDown);
  return { up, down };
}

export function Crumbs({ items }: { items: { label: string; to?: string }[] }) {
  return (
    <nav className="crumbs" aria-label="Път">
      {items.map((it, i) => (
        <span key={i} style={{ display: 'contents' }}>
          {i > 0 && <span aria-hidden="true">›</span>}
          {it.to ? (
            <Link className="lnk" to={it.to} style={{ fontWeight: 500 }}>
              {it.label}
            </Link>
          ) : (
            <span className="cur" aria-current="page">
              {it.label}
            </span>
          )}
        </span>
      ))}
    </nav>
  );
}

/** Visually hidden table with the data of a chart, for screen readers (spec §13). */
export function SrTable({ caption, header, rows }: { caption: string; header: string[]; rows: (string | number)[][] }) {
  return (
    // the class sits on a wrapper: width/height/overflow do not apply to an element with display: table
    <div className="sr-only">
      <table>
      <caption>{caption}</caption>
      <thead>
        <tr>{header.map((h) => <th key={h}>{h}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>
        ))}
      </tbody>
      </table>
    </div>
  );
}

/**
 * Expand / collapse toggle (FIX_SPEC_1 A6): expanding keeps the scroll position; collapsing brings the card's
 * top back into view (16 px below the viewport top) when it is above the viewport. Focus stays on the button.
 */
export function CollapseButton({ expanded, onToggle, more, less, className = '' }: {
  expanded: boolean; onToggle: () => void; more: string; less: string; className?: string;
}) {
  const ref = useRef<HTMLButtonElement>(null);
  const pending = useRef(false);
  useLayoutEffect(() => {
    if (!pending.current) return;
    pending.current = false;
    const btn = ref.current;
    if (!btn) return;
    if (!expanded) {
      const card = btn.closest('.card') as HTMLElement | null;
      const top = card?.getBoundingClientRect().top ?? 0;
      if (card && top < 0) window.scrollTo({ top: window.scrollY + top - 16, behavior: 'instant' as ScrollBehavior });
    }
    btn.focus({ preventScroll: true });
  }, [expanded]);
  return (
    <button ref={ref} type="button" className={'btn-ghost ' + className} aria-expanded={expanded}
      onClick={() => { pending.current = true; onToggle(); }}>
      {expanded ? less : more}
    </button>
  );
}
