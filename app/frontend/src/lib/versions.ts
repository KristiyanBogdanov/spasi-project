// Version helpers mirrored from the backend (spec §8.1).
import type { VersionInfo } from '../api/client';

export function asOfMs(v: VersionInfo): number {
  return Date.parse(v.as_of + 'T00:00:00Z');
}

/** Latest version at least 12 months before version i; else the first version (the version itself when i = 0). */
export function defaultBaseIndex(versions: VersionInfo[], i: number): number {
  const d = new Date(versions[i].as_of + 'T00:00:00Z');
  const limit = new Date(Date.UTC(d.getUTCFullYear() - 1, d.getUTCMonth(), d.getUTCDate()));
  if (limit.getUTCMonth() !== d.getUTCMonth()) limit.setUTCDate(0); // 29 Feb -> 28 Feb
  let best = -1;
  for (let k = 0; k < i; k += 1) if (asOfMs(versions[k]) <= limit.getTime()) best = k;
  return best < 0 ? 0 : best;
}

function monthsBetween(a: VersionInfo, b: VersionInfo): number {
  const x = new Date(a.as_of + 'T00:00:00Z');
  const y = new Date(b.as_of + 'T00:00:00Z');
  return (y.getUTCFullYear() - x.getUTCFullYear()) * 12 + (y.getUTCMonth() - x.getUTCMonth()) + (y.getUTCDate() - x.getUTCDate()) / 31;
}

/** Index pairs (k-1, k) of consecutive versions more than 6 months apart: the time axis breaks between them. */
export function axisBreaks(versions: VersionInfo[]): [number, number][] {
  const out: [number, number][] = [];
  for (let k = 1; k < versions.length; k += 1) if (monthsBetween(versions[k - 1], versions[k]) > 6) out.push([k - 1, k]);
  return out;
}

/** Index of the last version of the initial filling period (07.2019 – 12.2020); -1 if none. */
export function fillEndIndex(versions: VersionInfo[]): number {
  let idx = -1;
  versions.forEach((v, i) => {
    if (v.as_of <= '2020-12-31') idx = i;
  });
  return idx;
}

/** First version from 01.2021 on (profiles start there, spec §11.6.3). */
export function from2021Index(versions: VersionInfo[]): number {
  const i = versions.findIndex((v) => v.as_of >= '2021-01-01');
  return i < 0 ? 0 : i;
}
