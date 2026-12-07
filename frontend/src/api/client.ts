/** Thin fetch wrapper: same origin, GET only, typed errors. */
export const API_BASE = "/api/v1";

export type Params = Record<string, string | number | boolean | string[] | null | undefined>;

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown> | undefined;

  constructor(status: number, code: string, message: string, details?: Record<string, unknown>) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

/** Build a query string: empty values are dropped, lists are sorted and comma separated. */
export function query(params: Params = {}): string {
  const sp = new URLSearchParams();
  for (const key of Object.keys(params).sort()) {
    const value = params[key];
    if (value === null || value === undefined || value === "") continue;
    if (Array.isArray(value)) {
      if (value.length) sp.set(key, [...new Set(value)].sort().join(","));
    } else sp.set(key, String(value));
  }
  const text = sp.toString();
  return text ? `?${text}` : "";
}

export function apiUrl(path: string, params: Params = {}): string {
  return `${API_BASE}${path}${query(params)}`;
}

export async function apiGet<T>(path: string, params: Params = {}, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(apiUrl(path, params), { signal, headers: { Accept: "application/json" } });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(0, "network_error", "The server could not be reached.");
  }
  if (!response.ok) {
    let body: { code?: string; message?: string; details?: Record<string, unknown> } = {};
    try {
      body = await response.json();
    } catch {
      /* a non-JSON error body carries nothing we can show */
    }
    throw new ApiError(response.status, body.code ?? "internal_error", body.message ?? "Request failed.", body.details);
  }
  return (await response.json()) as T;
}

export function isApiError(err: unknown, code?: string): err is ApiError {
  return err instanceof ApiError && (code === undefined || err.code === code);
}
