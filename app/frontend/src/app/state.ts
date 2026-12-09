// Global state: the registry version (v) and the comparison version (b) live in the URL (spec §10.1).
import { useQuery } from '@tanstack/react-query';
import { useCallback, useMemo } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router';
import { getJson, type Meta, type VersionInfo } from '../api/client';
import { defaultBaseIndex } from '../lib/versions';

export function useMeta() {
  return useQuery({ queryKey: ['meta'], queryFn: () => getJson<Meta>('meta'), staleTime: 5 * 60 * 1000 });
}

export interface Versions {
  meta: Meta;
  versions: VersionInfo[];
  iv: number;
  ib: number;
  v: string;
  b: string;
  isLatest: boolean;
  isDefaultB: boolean;
  setV: (label: string) => void;
  setB: (label: string) => void;
}

/** Resolve v and b from the URL; unknown labels fall back to the defaults. */
export function resolveVersions(meta: Meta, vParam: string | null, bParam: string | null) {
  const versions = meta.versions;
  const labels = versions.map((x) => x.label);
  let iv = vParam ? labels.indexOf(vParam) : -1;
  if (iv < 0) iv = versions.length - 1;
  const defB = defaultBaseIndex(versions, iv);
  let ib = bParam ? labels.indexOf(bParam) : -1;
  if (ib < 0 || (ib >= iv && iv > 0)) ib = defB;
  return { iv, ib, defB };
}

export function useVersions(meta: Meta | undefined): Versions | null {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const vParam = params.get('v');
  const bParam = params.get('b');
  const update = useCallback(
    (changes: Record<string, string | null>) => {
      const next = new URLSearchParams(location.search);
      for (const [k, val] of Object.entries(changes)) {
        if (val === null || val === '') next.delete(k);
        else next.set(k, val);
      }
      const s = next.toString();
      navigate({ pathname: location.pathname, search: s ? '?' + s : '' }, { replace: false });
    },
    [location.pathname, location.search, navigate],
  );
  return useMemo(() => {
    if (!meta || meta.versions.length === 0) return null;
    const { iv, ib, defB } = resolveVersions(meta, vParam, bParam);
    const versions = meta.versions;
    const last = versions.length - 1;
    return {
      meta,
      versions,
      iv,
      ib,
      v: versions[iv].label,
      b: versions[ib].label,
      isLatest: iv === last,
      isDefaultB: ib === defB,
      // choosing a version resets the comparison to its default (spec §8.1)
      setV: (label: string) => update({ v: label === versions[last].label ? null : label, b: null }),
      setB: (label: string) => {
        const i = versions.findIndex((x) => x.label === label);
        update({ b: i === defaultBaseIndex(versions, iv) ? null : label });
      },
    };
  }, [meta, vParam, bParam, update]);
}

/** Build a link that keeps v and b (spec §10.1: they are carried between screens). */
export function useLinkTo() {
  const [params] = useSearchParams();
  return useCallback(
    (pathname: string, extra: Record<string, string | null | undefined> = {}) => {
      const next = new URLSearchParams();
      for (const k of ['v', 'b']) {
        const val = params.get(k);
        if (val) next.set(k, val);
      }
      for (const [k, val] of Object.entries(extra)) if (val) next.set(k, val);
      const s = next.toString();
      return pathname + (s ? '?' + s : '');
    },
    [params],
  );
}

/** Read/write screen-specific URL parameters; defaults are omitted from the URL. */
export function useParam(name: string, def: string): [string, (value: string, extra?: Record<string, string | null>) => void] {
  const [params, setParams] = useSearchParams();
  const value = params.get(name) ?? def;
  const set = useCallback(
    (val: string, extra: Record<string, string | null> = {}) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (val === def || val === '') next.delete(name);
          else next.set(name, val);
          for (const [k, x] of Object.entries(extra)) {
            if (x === null || x === '') next.delete(k);
            else next.set(k, x);
          }
          return next;
        },
        { replace: true },
      );
    },
    [name, def, setParams],
  );
  return [value, set];
}
