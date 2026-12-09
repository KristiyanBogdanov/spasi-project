// Typed API client (spec §9). Field names follow the API; display strings come from the database.
export interface VersionInfo { label: string; display: string; as_of: string; precision: 'day' | 'month' }
export interface NamedCode { code: string; name: string }
export interface MuniInfo extends NamedCode { district: string }
export interface SportInfo { slug: string; name: string; short: string }
export interface Meta {
  versions: VersionInfo[];
  default_v: string;
  default_b_for: Record<string, string>;
  districts: NamedCode[];
  municipalities: MuniInfo[];
  sports: SportInfo[];
  federations: SportInfo[];
  sources: {
    terms_of_use_name: string | null;
    ekatte_as_of: string | null;
    boundaries_version: string | null;
    boundaries_as_of: string | null;
    last_checked_at: string | null;
  };
}
export interface Status {
  state: 'ready' | 'bootstrapping' | 'failed';
  progress: { step: string; done: number; total: number } | null;
  last_checked_at: string | null;
  last_published_at: string | null;
  latest_version: string | null;
  last_run: { status: string; reason_code: string | null } | null;
}

export class ApiFailure extends Error {
  constructor(public status: number, public code: string) {
    super(code);
  }
}

export type Params = Record<string, string | number | null | undefined>;

export function apiUrl(path: string, params: Params = {}): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== '') qs.set(k, String(v));
  const s = qs.toString();
  return '/api/' + path + (s ? '?' + s : '');
}

export async function getJson<T>(path: string, params: Params = {}): Promise<T> {
  const res = await fetch(apiUrl(path, params), { headers: { Accept: 'application/json' } });
  if (!res.ok) {
    let code = 'http_' + res.status;
    try {
      code = (await res.json()).error ?? code;
    } catch {
      /* not JSON */
    }
    throw new ApiFailure(res.status, code);
  }
  return res.json() as Promise<T>;
}
