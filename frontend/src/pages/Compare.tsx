/** Comparisons (FR-C01..C04): 2 to 5 objects of one kind, a stated common context, optional context rows. */
import { Group, MultiSelect, Stack, Switch, Text } from "@mantine/core";
import { useMemo, useRef, useState } from "react";
import { apiUrl } from "../api/client";
import { useCompare } from "../api/queries";
import type { CompareRow, Level, Metric } from "../api/types";
import { ChartFrame } from "../components/charts/ChartFrame";
import { GroupedBarChart } from "../components/charts/Charts";
import type { EChartHandle } from "../components/charts/EChart";
import { CopyLinkButton, InvalidParams, PageHeader } from "../components/common/Common";
import {
  ClearFilters,
  describeFilters,
  FederationMultiSelect,
  LevelSwitch,
  MetricSelect,
  regionOptions,
  RegionSelect,
  Segmented,
  SnapshotSelect,
  SportMultiSelect,
} from "../components/filters/Filters";
import { QueryBoundary } from "../components/states/States";
import { DataTable, type Column } from "../components/tables/DataTable";
import { Notice } from "../components/common/Notice";
import { t } from "../i18n/bg";
import { fmtInt, fmtLabel, fmtPct, fmtSigned, fmtSignedPct, trend } from "../lib/format";
import { checkMembership, COMMON, METRICS_ALL, PATTERNS, useUrlState } from "../state/urlState";
import { figureMeta, setsOf, useBase, versionText } from "./shared";

export const MAX_OBJECTS = 5;

const SCHEMA = {
  ...COMMON,
  kind: { kind: "enum", values: ["district", "municipality", "sport", "federation"], default: "district" },
  ids: { kind: "list", pattern: PATTERNS.anyId, max: MAX_OBJECTS },
  metric: { kind: "enum", values: METRICS_ALL, default: "registrations" },
  mode: { kind: "enum", values: ["state", "change"], default: "state" },
  a: { kind: "id", pattern: PATTERNS.snapshot },
  b: { kind: "id", pattern: PATTERNS.snapshot },
  sport: { kind: "list", pattern: PATTERNS.sport, max: 50 },
  federation: { kind: "list", pattern: PATTERNS.federation, max: 50 },
  level: { kind: "enum", values: ["district", "municipality"], default: "district" },
  region: { kind: "id", pattern: PATTERNS.region },
  context: { kind: "bool", default: false },
} as const;

/** Adding a sixth object is refused with a message; the current five are kept. */
export function addObject(current: string[], next: string[]): { ids: string[]; refused: boolean } {
  if (next.length > MAX_OBJECTS) return { ids: current, refused: true };
  return { ids: next, refused: false };
}

export function ComparePage() {
  const url = useUrlState(SCHEMA);
  const v0 = url.values;
  const base = useBase(v0.snapshot);
  const sets = setsOf(base.dims);
  const kind = v0.kind;
  const level = v0.level as Level;
  const geo = kind === "district" || kind === "municipality";
  const idSet =
    kind === "district"
      ? sets.district
      : kind === "municipality"
        ? sets.municipality
        : kind === "sport"
          ? sets.sport
          : sets.federation;
  const checked = checkMembership(
    {
      ids: v0.ids,
      sport: kind === "sport" ? [] : v0.sport,
      federation: kind === "federation" ? [] : v0.federation,
      region: geo ? null : v0.region,
      a: v0.a,
      b: v0.b,
    },
    {
      ids: idSet,
      sport: sets.sport,
      federation: sets.federation,
      region: level === "district" ? sets.district : sets.municipality,
      a: base.labels,
      b: base.labels,
    },
  );
  const v = { ...v0, ...checked.values };
  const invalid = [...url.invalid, ...base.invalid, ...checked.invalid];
  const [refused, setRefused] = useState(false);
  const chartRef = useRef<EChartHandle>(null);

  const change = v.mode === "change" && base.snaps.length >= 2;
  const order = useMemo(() => new Map(base.snaps.map((s, i) => [s.label, i])), [base.snaps]);
  const a = v.a ?? base.snaps[base.snaps.length - 2]?.label ?? null;
  const b = v.b ?? base.latest?.label ?? null;
  const ordered = !change || (!!a && !!b && (order.get(a) ?? 0) < (order.get(b) ?? 0));

  const options = useMemo(() => {
    if (kind === "district" || kind === "municipality") return regionOptions(base.dims, kind);
    if (kind === "sport")
      return (base.dims?.sports ?? []).filter((s) => !s.unknown).map((s) => ({ value: s.id, label: s.canonical_name }));
    return (base.dims?.federations ?? [])
      .filter((f) => f.id !== "000")
      .map((f) => ({ value: f.id, label: `${f.canonical_name} (${f.id})` }));
  }, [kind, base.dims]);
  const nameOf = useMemo(() => new Map(options.map((o) => [o.value, o.label])), [options]);

  const params = {
    revision: base.revision,
    kind,
    ids: v.ids,
    metric: v.metric,
    snapshot: change ? null : base.snapshotParam,
    a: change ? a : null,
    b: change ? b : null,
    sport: v.sport,
    federation: v.federation,
    level: !geo && v.region ? level : null,
    region: geo ? null : v.region,
    context: v.context ? "true" : null,
  };
  const enough = v.ids.length >= 2;
  const compare = useCompare(params, enough && ordered && !base.loading);
  const metric = v.metric as Metric;
  const metricName = (t.metric as Record<string, string>)[metric];
  const unit = (t.unit as Record<string, string>)[metric];
  const contextText = describeFilters(base.dims, {
    sports: v.sport,
    federations: v.federation,
    region: geo ? null : v.region,
    level,
  });

  return (
    <Stack gap="md" data-testid="page-compare">
      <PageHeader title={t.compare.title} lead={t.compare.lead}>
        {compare.data && enough && (
          <CopyLinkButton
            search={url.search({
              ...v,
              revision: compare.data.dataset_revision,
              snapshot: change ? null : (compare.data.snapshot?.label ?? null),
              a: change ? a : null,
              b: change ? b : null,
            })}
          />
        )}
      </PageHeader>
      <InvalidParams names={invalid} />
      <section aria-label={t.filters.title} className="sa-surface" style={{ padding: 12 }}>
        <Group align="flex-end" gap="sm">
          <Segmented
            label={t.compare.kind}
            value={kind}
            onChange={(k) => {
              setRefused(false);
              url.set({ kind: k, ids: [], region: null }, { push: true });
            }}
            options={Object.entries(t.compare.kinds).map(([value, label]) => ({ value, label }))}
            testId="kind-switch"
          />
          <MultiSelect
            label={t.compare.objects}
            data={options}
            value={v.ids}
            onChange={(next) => {
              const result = addObject(v.ids, next);
              setRefused(result.refused);
              if (!result.refused) url.set({ ids: result.ids });
            }}
            searchable
            clearable
            hidePickedOptions
            nothingFoundMessage={t.filters.nothingFound}
            w={{ base: "100%", sm: 420 }}
            size="sm"
            data-testid="objects-select"
            error={refused ? t.compare.limit : undefined}
            comboboxProps={{ withinPortal: true }}
          />
          <MetricSelect value={v.metric} onChange={(m) => url.set({ metric: m })} metrics={METRICS_ALL} />
          <Segmented
            label={t.compare.mode}
            value={change ? "change" : "state"}
            onChange={(m) => url.set({ mode: m })}
            options={[
              { value: "state", label: t.compare.oneVersion },
              { value: "change", label: t.compare.twoVersions },
            ]}
            testId="mode-switch"
          />
          {change ? (
            <>
              <SnapshotSelect
                label={t.filters.versionA}
                snapshots={base.snaps}
                value={a}
                onChange={(l) => url.set({ a: l })}
                allowLatest={false}
                testId="snapshot-a"
                disabledAfter={b}
              />
              <SnapshotSelect
                label={t.filters.versionB}
                snapshots={base.snaps}
                value={b}
                onChange={(l) => url.set({ b: l })}
                allowLatest={false}
                testId="snapshot-b"
                disabledBefore={a}
              />
            </>
          ) : (
            <SnapshotSelect
              snapshots={base.snaps}
              value={base.snapshotParam}
              onChange={(l) => url.set({ snapshot: l })}
            />
          )}
          {kind !== "sport" && (
            <SportMultiSelect dims={base.dims} value={v.sport} onChange={(ids) => url.set({ sport: ids })} />
          )}
          {kind !== "federation" && (
            <FederationMultiSelect
              dims={base.dims}
              value={v.federation}
              onChange={(ids) => url.set({ federation: ids })}
            />
          )}
          {!geo && (
            <>
              <LevelSwitch value={level} onChange={(l) => url.set({ level: l, region: null })} />
              <RegionSelect
                dims={base.dims}
                level={level}
                value={v.region}
                onChange={(code) => url.set({ region: code })}
                label={t.filters.region}
              />
            </>
          )}
          <Switch
            label={t.compare.context}
            checked={v.context}
            onChange={(e) => url.set({ context: e.currentTarget.checked })}
            data-testid="context-switch"
            description={t.compare.contextHelp}
          />
          <ClearFilters
            onClear={() => {
              setRefused(false);
              url.set({
                ids: [],
                metric: "registrations",
                mode: "state",
                a: null,
                b: null,
                sport: [],
                federation: [],
                region: null,
                context: false,
                snapshot: null,
              });
            }}
          />
        </Group>
        {refused && (
          <Notice
            color="orange"

            mt="xs"
            role="alert"
            data-testid="limit-message"
            title={`⚠ ${t.compare.limit}`}
          />
        )}
        <Text size="sm" mt={8} data-testid="compare-context">
          <strong>{t.compare.contextScope}:</strong>{" "}
          {contextText === t.figure.noFilters ? t.compare.contextNone : contextText}
        </Text>
      </section>

      {!enough ? (
        <Notice color="gray" title={`ⓘ ${t.compare.needTwo}`} data-testid="need-two" />
      ) : !ordered ? (
        <Notice color="orange" title={`⚠ ${t.history.transitions.order}`} />
      ) : (
        <QueryBoundary query={compare} lines={8}>
          {(d, stale) => {
            const targets = d.data.filter((r) => r.role === "target");
            const rowName = (r: CompareRow) =>
              r.role === "context"
                ? r.kind === "country"
                  ? t.common.country
                  : r.kind === "selection"
                    ? t.common.selection
                    : r.name
                : (nameOf.get(r.id ?? "") ?? r.name);
            const versionLine = change ? t.atlas.aVsB(versionText(d.a), versionText(d.b)) : versionText(d.snapshot);
            const title = t.compare.chartTitle(metricName);
            const scope = `${change ? t.figure.versions : t.figure.version}: ${versionLine} · ${t.compare.contextScope}: ${contextText === t.figure.noFilters ? t.compare.contextNone : contextText}`;
            const groups = change
              ? [
                  { name: `A · ${fmtLabel(d.a?.label)}`, values: targets.map((r) => r.values[metric]) },
                  { name: `B · ${fmtLabel(d.b?.label)}`, values: targets.map((r) => r.values_b?.[metric] ?? null) },
                ]
              : [{ name: metricName, values: targets.map((r) => r.values[metric]) }];
            const columns: Column<CompareRow>[] = [
              { key: "name", header: t.compare.object, render: (r) => rowName(r) },
              {
                key: "role",
                header: t.compare.role,
                render: (r) => (r.role === "context" ? `⊃ ${t.compare.contextRow}` : t.compare.target),
              },
            ];
            if (change) {
              columns.push(
                {
                  key: "a",
                  header: `A (${fmtLabel(d.a?.label)})`,
                  numeric: true,
                  render: (r) => fmtInt(r.changes?.[metric]?.a),
                },
                {
                  key: "b",
                  header: `B (${fmtLabel(d.b?.label)})`,
                  numeric: true,
                  render: (r) => fmtInt(r.changes?.[metric]?.b),
                },
                {
                  key: "delta",
                  header: t.atlas.delta,
                  numeric: true,
                  render: (r) => `${trend(r.changes?.[metric]?.delta).symbol} ${fmtSigned(r.changes?.[metric]?.delta)}`,
                },
                {
                  key: "delta_pct",
                  header: t.atlas.deltaPct,
                  numeric: true,
                  render: (r) =>
                    r.changes?.[metric]?.delta_pct === null || r.changes?.[metric]?.delta_pct === undefined
                      ? t.common.notApplicable
                      : fmtSignedPct(r.changes[metric].delta_pct),
                },
              );
            } else {
              for (const m of METRICS_ALL)
                columns.push({
                  key: m,
                  header: (t.metric as Record<string, string>)[m],
                  numeric: true,
                  render: (r) => fmtInt(r.values[m as Metric]),
                });
              columns.push({
                key: "share",
                header: t.compare.shareOf,
                numeric: true,
                help: t.compare.shareHelp,
                render: (r) => (r.role === "context" ? "–" : fmtPct(r.values.share)),
              });
            }
            return (
              <ChartFrame
                title={title}
                unit={unit}
                scope={scope}
                note={v.context ? t.compare.contextHelp : t.compare.shareHelp}
                anchor="glossary"
                warnings={d.warnings}
                stale={stale}
                testId="compare-frame"
                exportSpec={{
                  filename: `sportatlas_compare_${kind}_${d.dataset_revision}`,
                  csvUrl: apiUrl("/export/compare.csv", params),
                  figure: () => (chartRef.current?.figure() ? { body: chartRef.current.figure()! } : null),
                  meta: figureMeta({
                    title,
                    unit,
                    version: versionLine,
                    filters: contextText,
                    source: d.source,
                    revision: d.dataset_revision,
                    boundaries: geo,
                  }),
                }}
                table={
                  <DataTable
                    testId="compare-table"
                    caption={t.compare.tableCaption}
                    rows={d.data}
                    rowKey={(r) => `${r.role}:${r.kind}:${r.id ?? ""}`}
                    columns={columns}
                  />
                }
              >
                <Stack gap="sm">
                  <GroupedBarChart
                    ref={chartRef}
                    categories={targets.map(rowName)}
                    groups={groups}
                    unitShort={metricName}
                    ariaLabel={`${title}. ${scope}`}
                  />
                  <DataTable
                    testId="compare-table-inline"
                    caption={t.compare.tableCaption}
                    rows={d.data}
                    rowKey={(r) => `${r.role}:${r.kind}:${r.id ?? ""}`}
                    columns={columns}
                    maxHeight={360}
                  />
                </Stack>
              </ChartFrame>
            );
          }}
        </QueryBoundary>
      )}
    </Stack>
  );
}
