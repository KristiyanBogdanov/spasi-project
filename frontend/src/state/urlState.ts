/**
 * Typed view state in the URL search parameters (FR-X01). There is no localStorage:
 * back, forward, refresh and a copied link all restore the same view.
 *
 * A schema lists, for each page, every parameter with its type, allowed values and default.
 * Defaults are never written to the URL. An invalid value is ignored and reported, never guessed.
 */
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

export type ParamSpec =
  | { kind: "enum"; values: readonly string[]; default: string }
  | { kind: "id"; pattern: RegExp }
  | { kind: "list"; pattern: RegExp; max: number }
  | { kind: "bool"; default: boolean };

export type Schema = Record<string, ParamSpec>;

export type ValueOf<P extends ParamSpec> = P extends { kind: "enum" }
  ? string
  : P extends { kind: "id" }
    ? string | null
    : P extends { kind: "list" }
      ? string[]
      : boolean;

export type Values<S extends Schema> = { [K in keyof S]: ValueOf<S[K]> };

export const PATTERNS = {
  snapshot: /^\d{4}-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?$/,
  revision: /^r-[0-9a-f]{12}$/,
  sport: /^s\d{3}$/,
  federation: /^\d{3}$/,
  region: /^[A-Z]{3}(\d{2})?$/,
  period: /^\d{4}(-(0[1-9]|1[0-2]))?$/,
  anyId: /^[A-Za-z0-9]{1,8}$/,
} as const;

/** Parameters shared by every data page. */
export const COMMON = {
  snapshot: { kind: "id", pattern: PATTERNS.snapshot },
  revision: { kind: "id", pattern: PATTERNS.revision },
} as const satisfies Schema;

export const METRICS_ATLAS = ["registrations", "entities", "diversity"] as const;
export const METRICS_ALL = [
  "registrations",
  "entities",
  "diversity",
  "reach_municipalities",
  "reach_districts",
] as const;

export function defaultOf(spec: ParamSpec): unknown {
  if (spec.kind === "enum") return spec.default;
  if (spec.kind === "bool") return spec.default;
  if (spec.kind === "list") return [];
  return null;
}

/** Parse the search parameters against a schema. Returns the values and the names of invalid parameters. */
export function parseParams<S extends Schema>(
  schema: S,
  sp: URLSearchParams,
): { values: Values<S>; invalid: string[] } {
  const values: Record<string, unknown> = {};
  const invalid: string[] = [];
  for (const [key, spec] of Object.entries(schema)) {
    const raw = sp.get(key);
    if (raw === null || raw === "") {
      values[key] = defaultOf(spec);
      continue;
    }
    if (spec.kind === "enum") {
      if (spec.values.includes(raw)) values[key] = raw;
      else {
        values[key] = spec.default;
        invalid.push(key);
      }
    } else if (spec.kind === "bool") {
      if (raw === "true" || raw === "false") values[key] = raw === "true";
      else {
        values[key] = spec.default;
        invalid.push(key);
      }
    } else if (spec.kind === "id") {
      if (spec.pattern.test(raw)) values[key] = raw;
      else {
        values[key] = null;
        invalid.push(key);
      }
    } else {
      const parts = [
        ...new Set(
          raw
            .split(",")
            .map((p) => p.trim())
            .filter(Boolean),
        ),
      ];
      const good = parts.filter((p) => spec.pattern.test(p)).sort();
      if (good.length !== parts.length || good.length > spec.max) invalid.push(key);
      values[key] = good.slice(0, spec.max);
    }
  }
  return { values: values as Values<S>, invalid };
}

/** Serialise values back to search parameters: defaults are omitted, lists are sorted and comma separated. */
export function serializeParams<S extends Schema>(schema: S, values: Partial<Values<S>>): URLSearchParams {
  const sp = new URLSearchParams();
  for (const [key, spec] of Object.entries(schema)) {
    const value = (values as Record<string, unknown>)[key];
    if (value === undefined || value === null) continue;
    if (spec.kind === "list") {
      const list = [...new Set(value as string[])].sort();
      if (list.length) sp.set(key, list.join(","));
    } else if (spec.kind === "bool") {
      if (value !== spec.default) sp.set(key, String(value));
    } else if (spec.kind === "enum") {
      if (value !== spec.default) sp.set(key, String(value));
    } else if (value !== "") {
      sp.set(key, String(value));
    }
  }
  return sp;
}

export function toSearch<S extends Schema>(schema: S, values: Partial<Values<S>>): string {
  const text = serializeParams(schema, values).toString();
  return text ? `?${text}` : "";
}

export interface UrlState<S extends Schema> {
  values: Values<S>;
  invalid: string[];
  /** Interactive edits replace the history entry; meaningful navigation passes `push`. */
  set: (patch: Partial<Values<S>>, options?: { push?: boolean }) => void;
  /** Search string of this page with a patch applied (for links). */
  search: (patch?: Partial<Values<S>>) => string;
}

export function useUrlState<S extends Schema>(schema: S): UrlState<S> {
  const [sp, setSp] = useSearchParams();
  const { values, invalid } = useMemo(() => parseParams(schema, sp), [schema, sp]);
  const set = useCallback(
    (patch: Partial<Values<S>>, options?: { push?: boolean }) => {
      setSp((current) => serializeParams(schema, { ...parseParams(schema, current).values, ...patch }), {
        replace: !options?.push,
      });
    },
    [schema, setSp],
  );
  const search = useCallback(
    (patch?: Partial<Values<S>>) => toSearch(schema, { ...values, ...patch }),
    [schema, values],
  );
  return { values, invalid, set, search };
}

/**
 * Check identifiers that depend on the data (versions, categories, regions). Unknown ones are dropped
 * from the values and reported by parameter name, so the page can show a visible notice.
 */
export function checkMembership<V extends Record<string, unknown>>(
  values: V,
  known: Partial<Record<keyof V, ReadonlySet<string> | undefined>>,
): { values: V; invalid: string[] } {
  const out: Record<string, unknown> = { ...values };
  const invalid: string[] = [];
  for (const [key, set] of Object.entries(known) as [string, ReadonlySet<string> | undefined][]) {
    if (!set) continue; // the reference list is still loading: nothing can be judged yet
    const value = out[key];
    if (Array.isArray(value)) {
      const good = (value as string[]).filter((v) => set.has(v));
      if (good.length !== value.length) invalid.push(key);
      out[key] = good;
    } else if (typeof value === "string" && value !== "" && !set.has(value)) {
      invalid.push(key);
      out[key] = null;
    }
  }
  return { values: out as V, invalid };
}

/** Compatible filters carried from one page to another (version, revision, sport, federation, region). */
export function carry(values: Record<string, unknown>, keys: string[]): string {
  const sp = new URLSearchParams();
  for (const key of keys) {
    const v = values[key];
    if (Array.isArray(v)) {
      if (v.length) sp.set(key, [...v].sort().join(","));
    } else if (typeof v === "string" && v !== "") sp.set(key, v);
  }
  const text = sp.toString();
  return text ? `?${text}` : "";
}
