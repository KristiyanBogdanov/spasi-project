/** Helpers shared by the pages: resolved version, dimensions, figure metadata. */
import { useMemo } from "react";
import { useDimensions, useSnapshots } from "../api/queries";
import type { Source, SnapshotRow } from "../api/types";
import { useApp } from "../app/AppContext";
import { sourceText } from "../components/common/Common";
import { t } from "../i18n/bg";
import { fmtLabel } from "../lib/format";
import type { FigureMeta } from "../lib/svgExport";

export interface Base {
  revision: string | null;
  snaps: SnapshotRow[];
  labels: Set<string> | undefined;
  latest: SnapshotRow | undefined;
  /** The version that is shown: the one from the URL when valid, else the newest. */
  snapshot: SnapshotRow | undefined;
  snapshotParam: string | null;
  invalid: string[];
  loading: boolean;
  snapshotsQuery: ReturnType<typeof useSnapshots>;
  dims: ReturnType<typeof useDimensions>["data"] extends infer D
    ? D extends { data: infer X }
      ? X
      : undefined
    : undefined;
  dimsQuery: ReturnType<typeof useDimensions>;
}

export function useBase(snapshotParam: string | null): Base {
  const { revision } = useApp();
  const snapshotsQuery = useSnapshots(revision);
  const snaps = useMemo(() => snapshotsQuery.data?.data.active ?? [], [snapshotsQuery.data]);
  const labels = useMemo(
    () => (snapshotsQuery.data ? new Set(snaps.map((s) => s.label)) : undefined),
    [snapshotsQuery.data, snaps],
  );
  const invalid: string[] = [];
  let valid = snapshotParam;
  if (snapshotParam && labels && !labels.has(snapshotParam)) {
    invalid.push("snapshot");
    valid = null;
  }
  const latest = snaps[snaps.length - 1];
  const snapshot = valid ? snaps.find((s) => s.label === valid) : latest;
  const dimsQuery = useDimensions(revision, snapshot ? (valid ?? null) : null);
  return {
    revision,
    snaps,
    labels,
    latest,
    snapshot,
    snapshotParam: valid,
    invalid,
    loading: snapshotsQuery.isLoading,
    snapshotsQuery,
    dims: dimsQuery.data?.data as Base["dims"],
    dimsQuery,
  };
}

export function versionText(s: { label: string; precision: string } | null | undefined): string {
  if (!s) return "";
  return `${fmtLabel(s.label)}${s.precision === "month" ? ` (${t.common.monthPrecision})` : ""}`;
}

export function figureMeta(opts: {
  title: string;
  unit?: string;
  version?: string;
  filters?: string;
  notes?: string[];
  source: Source | undefined;
  revision: string | undefined;
  boundaries?: boolean;
}): FigureMeta {
  const lines: string[] = [];
  if (opts.unit) lines.push(`${t.figure.unit}: ${opts.unit}`);
  if (opts.version) lines.push(`${t.figure.version}: ${opts.version}`);
  if (opts.filters) lines.push(`${t.figure.filters}: ${opts.filters}`);
  const source = [`${t.figure.source}: ${sourceText(opts.source)}. ${t.app.unofficial}`];
  if (opts.boundaries) source.push(t.figure.boundaries);
  if (opts.revision) source.push(`${t.figure.revision}: ${opts.revision}`);
  return { title: opts.title, lines, notes: opts.notes ?? [], source };
}

export function setsOf(dims: Base["dims"]) {
  if (!dims) return { sport: undefined, federation: undefined, district: undefined, municipality: undefined };
  return {
    sport: new Set(dims.sports.map((s) => s.id)),
    federation: new Set(dims.federations.map((f) => f.id)),
    district: new Set(dims.districts.map((d) => d.code)),
    municipality: new Set(dims.municipalities.map((m) => m.code)),
  };
}
