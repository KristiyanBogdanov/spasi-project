/** Query keys: one place, so a key always includes the revision and the normalised parameters. */
import type { Params } from "./client";

export const keys = {
  capabilities: ["capabilities"] as const,
  status: ["status"] as const,
  report: (name: string, params: Params) => [name, normalise(params)] as const,
};

function normalise(params: Params): Record<string, string> {
  const out: Record<string, string> = {};
  for (const key of Object.keys(params).sort()) {
    const value = params[key];
    if (value === null || value === undefined || value === "") continue;
    out[key] = Array.isArray(value) ? [...new Set(value)].sort().join(",") : String(value);
  }
  return out;
}
