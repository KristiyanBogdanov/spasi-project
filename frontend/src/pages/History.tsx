/** History (FR-H01..H06): observed series, differences between versions and explicit registry events. */
import { Group, MultiSelect, Select, SimpleGrid, Stack, Tabs, Text } from "@mantine/core";
import { useMemo, useRef } from "react";
import { apiUrl } from "../api/client";
import { useEvents, useHistory, useTransition, useTransitionsConsecutive } from "../api/queries";
import type { Level, Point } from "../api/types";
import { ChartFrame } from "../components/charts/ChartFrame";
import { DivergingBarChart, EventBarChart, HistoryLineChart, RankBarChart } from "../components/charts/Charts";
import type { EChartHandle } from "../components/charts/EChart";
import { CopyLinkButton, InvalidParams, Kpi, PageHeader, WarningList } from "../components/common/Common";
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
import { DataTable } from "../components/tables/DataTable";
import { Notice } from "../components/common/Notice";
import { t } from "../i18n/bg";
import { fmtInt, fmtLabel, fmtPeriod, fmtSigned } from "../lib/format";
import { checkMembership, COMMON, METRICS_ALL, PATTERNS, useUrlState, type UrlState } from "../state/urlState";
import { figureMeta, setsOf, useBase, versionText, type Base } from "./shared";

const SCHEMA = {
  ...COMMON,
  tab: { kind: "enum", values: ["series", "transitions", "events"], default: "series" },
  metric: { kind: "enum", values: METRICS_ALL, default: "registrations" },
  from: { kind: "id", pattern: /^\d{4}(-\d{2}){0,2}$/ },
  to: { kind: "id", pattern: /^\d{4}(-\d{2}){0,2}$/ },
  dim: { kind: "enum", values: ["none", "region", "sport", "federation"], default: "none" },
  series: { kind: "list", pattern: PATTERNS.anyId, max: 5 },
  level: { kind: "enum", values: ["district", "municipality"], default: "district" },
  region: { kind: "id", pattern: PATTERNS.region },
  sport: { kind: "list", pattern: PATTERNS.sport, max: 50 },
  federation: { kind: "list", pattern: PATTERNS.federation, max: 50 },
  granularity: { kind: "enum", values: ["snapshot", "year", "month"], default: "snapshot" },
  a: { kind: "id", pattern: PATTERNS.snapshot },
  b: { kind: "id", pattern: PATTERNS.snapshot },
  type: { kind: "enum", values: ["registrations", "deletions"], default: "registrations" },
} as const;

type Url = UrlState<typeof SCHEMA>;
type V = Url["values"];
const metricName = (m: string) => (t.metric as Record<string, string>)[m];
const unitName = (m: string) => (t.unit as Record<string, string>)[m];

export function HistoryPage() {
  const url = useUrlState(SCHEMA);
  const base = useBase(url.values.snapshot);
  const sets = setsOf(base.dims);
  const v0 = url.values;
  const level = v0.level as Level;
  const regionSet = level === "district" ? sets.district : sets.municipality;
  const seriesSet =
    v0.dim === "region"
      ? regionSet
      : v0.dim === "sport"
        ? sets.sport
        : v0.dim === "federation"
          ? sets.federation
          : undefined;
  const isEvents = v0.tab === "events";
  const checked = checkMembership(
    {
      sport: v0.sport,
      federation: v0.federation,
      region: v0.region,
      a: v0.a,
      b: v0.b,
      series: v0.dim === "none" ? [] : v0.series,
      from: isEvents ? null : v0.from,
      to: isEvents ? null : v0.to,
    },
    {
      sport: sets.sport,
      federation: sets.federation,
      region: regionSet,
      a: base.labels,
      b: base.labels,
      series: seriesSet,
      from: base.labels,
      to: base.labels,
    },
  );
  const v: V = {
    ...v0,
    ...checked.values,
    from: isEvents ? v0.from : checked.values.from,
    to: isEvents ? v0.to : checked.values.to,
  };
  const invalid = [...url.invalid, ...base.invalid, ...checked.invalid];
  return (
    <Stack gap="md" data-testid="page-history">
      <PageHeader title={t.history.title} lead={t.history.lead} />
      <InvalidParams names={invalid} />
      <Tabs
        value={v.tab}
        onChange={(tab) => tab && url.set({ tab, granularity: "snapshot", from: null, to: null }, { push: true })}
        keepMounted={false}
      >
        <Tabs.List aria-label={t.history.title}>
          <Tabs.Tab value="series" data-testid="tab-series">
            {t.history.tabs.series}
          </Tabs.Tab>
          <Tabs.Tab value="transitions" data-testid="tab-transitions">
            {t.history.tabs.transitions}
          </Tabs.Tab>
          <Tabs.Tab value="events" data-testid="tab-events">
            {t.history.tabs.events}
          </Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="series" pt="md">
          <SeriesTab url={url} v={v} base={base} />
        </Tabs.Panel>
        <Tabs.Panel value="transitions" pt="md">
          <TransitionsTab url={url} v={v} base={base} />
        </Tabs.Panel>
        <Tabs.Panel value="events" pt="md">
          <EventsTab url={url} v={v} base={base} />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}

interface TabProps {
  url: Url;
  v: V;
  base: Base;
}

/** Context filters shared by the tabs; the dimension that forms the series is not offered as a filter. */
function ContextFilters({ url, v, base, hide = [], region = true }: TabProps & { hide?: string[]; region?: boolean }) {
  const level = v.level as Level;
  return (
    <>
      {!hide.includes("sport") && (
        <SportMultiSelect dims={base.dims} value={v.sport} onChange={(ids) => url.set({ sport: ids })} />
      )}
      {!hide.includes("federation") && (
        <FederationMultiSelect dims={base.dims} value={v.federation} onChange={(ids) => url.set({ federation: ids })} />
      )}
      {region && !hide.includes("region") && (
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
    </>
  );
}

// ------------------------------------------------------------------------------------------------
function SeriesTab({ url, v, base }: TabProps) {
  const level = v.level as Level;
  const chartRef = useRef<EChartHandle>(null);
  const granularity = v.granularity === "year" ? "year" : "snapshot";
  const dim = v.dim;
  const params = {
    revision: base.revision,
    metric: v.metric,
    from: v.from,
    to: v.to,
    dim,
    series: dim === "none" ? [] : v.series,
    level: dim === "region" || v.region ? level : null,
    region: dim === "region" ? null : v.region,
    sport: dim === "sport" ? [] : v.sport,
    federation: dim === "federation" ? [] : v.federation,
    granularity,
  };
  const ready = dim === "none" || v.series.length > 0;
  const history = useHistory(params, ready && !base.loading);
  const options = useMemo(() => {
    if (dim === "region") return regionOptions(base.dims, level);
    if (dim === "sport")
      return (base.dims?.sports ?? []).filter((s) => !s.unknown).map((s) => ({ value: s.id, label: s.canonical_name }));
    if (dim === "federation")
      return (base.dims?.federations ?? [])
        .filter((f) => f.id !== "000")
        .map((f) => ({ value: f.id, label: `${f.canonical_name} (${f.id})` }));
    return [];
  }, [dim, base.dims, level]);
  const dirty = !!(
    v.from ||
    v.to ||
    v.series.length ||
    v.sport.length ||
    v.federation.length ||
    v.region ||
    dim !== "none" ||
    v.metric !== "registrations" ||
    granularity !== "snapshot"
  );
  const filters = describeFilters(base.dims, {
    sports: dim === "sport" ? [] : v.sport,
    federations: dim === "federation" ? [] : v.federation,
    region: dim === "region" ? null : v.region,
    level,
  });
  return (
    <Stack gap="md">
      <section aria-label={t.filters.title} className="sa-surface" style={{ padding: 12 }}>
        <Group align="flex-end" gap="sm">
          <MetricSelect value={v.metric} onChange={(m) => url.set({ metric: m })} metrics={METRICS_ALL} />
          <SnapshotSelect
            label={t.history.series.from}
            snapshots={base.snaps}
            value={v.from ?? base.snaps[0]?.label ?? null}
            onChange={(l) => url.set({ from: l === base.snaps[0]?.label ? null : l })}
            allowLatest={false}
            testId="range-from"
            disabledAfter={v.to ? base.snaps[(base.snaps.findIndex((s) => s.label === v.to) ?? 0) + 1]?.label : null}
          />
          <SnapshotSelect
            label={t.history.series.to}
            snapshots={base.snaps}
            value={v.to}
            onChange={(l) => url.set({ to: l })}
            testId="range-to"
            disabledBefore={
              v.from ? base.snaps[(base.snaps.findIndex((s) => s.label === v.from) ?? 0) - 1]?.label : null
            }
          />
          <Segmented
            label={t.history.series.granularity}
            value={granularity}
            onChange={(g) => url.set({ granularity: g })}
            options={[
              { value: "snapshot", label: t.history.series.bySnapshot },
              { value: "year", label: t.history.series.byYear },
            ]}
            testId="granularity-switch"
          />
          <Select
            label={t.history.series.dim}
            data={[
              { value: "none", label: t.history.series.dimNone },
              { value: "region", label: t.history.series.dimRegion },
              { value: "sport", label: t.history.series.dimSport },
              { value: "federation", label: t.history.series.dimFederation },
            ]}
            value={dim}
            onChange={(d) => d && url.set({ dim: d, series: [], region: d === "region" ? null : v.region })}
            allowDeselect={false}
            w={190}
            size="sm"
            data-testid="dim-select"
          />
          {dim === "region" && <LevelSwitch value={level} onChange={(l) => url.set({ level: l, series: [] })} />}
          {dim !== "none" && (
            <MultiSelect
              label={t.history.series.pick}
              description={t.history.series.pickHint}
              data={options}
              value={v.series}
              onChange={(ids) => url.set({ series: ids.slice(0, 5) })}
              maxValues={5}
              searchable
              clearable
              hidePickedOptions
              nothingFoundMessage={t.filters.nothingFound}
              w={{ base: "100%", sm: 380 }}
              size="sm"
              data-testid="series-select"
            />
          )}
          <ContextFilters url={url} v={v} base={base} hide={[dim]} />
          <ClearFilters
            onClear={() =>
              url.set({
                metric: "registrations",
                from: null,
                to: null,
                dim: "none",
                series: [],
                region: null,
                sport: [],
                federation: [],
                granularity: "snapshot",
                level: "district",
              })
            }
            disabled={!dirty}
          />
        </Group>
      </section>
      {!ready ? (
        <Notice color="gray" title={`ⓘ ${t.history.series.needSeries}`} data-testid="need-series" />
      ) : (
        <QueryBoundary query={history} lines={8}>
          {(d, stale) => {
            const series = d.data.series.map((s) => ({ ...s, name: s.name || metricName(v.metric) }));
            const periods: Point[] = series[0]?.points ?? [];
            const title = t.history.series.title(metricName(v.metric));
            const scope = `${fmtLabel(d.range.from)} – ${fmtLabel(d.range.to)} · ${t.figure.filters}: ${filters}`;
            return (
              <Stack gap="md" aria-live="polite">
                <Group justify="flex-end">
                  <CopyLinkButton
                    search={url.search({ ...v, revision: d.dataset_revision, from: d.range.from, to: d.range.to })}
                  />
                </Group>
                <ChartFrame
                  title={title}
                  unit={unitName(v.metric)}
                  scope={scope}
                  note={granularity === "year" ? t.history.series.yearNote : t.overview.historyNote}
                  anchor="coverage"
                  warnings={d.warnings}
                  stale={stale}
                  testId="history-frame"
                  exportSpec={{
                    filename: `sportatlas_history_${v.metric}_${d.dataset_revision}`,
                    csvUrl: apiUrl("/export/history.csv", params),
                    figure: () => (chartRef.current?.figure() ? { body: chartRef.current.figure()! } : null),
                    meta: figureMeta({
                      title,
                      unit: unitName(v.metric),
                      version: `${fmtLabel(d.range.from)} – ${fmtLabel(d.range.to)}`,
                      filters,
                      notes: [t.figure.gapNote],
                      source: d.source,
                      revision: d.dataset_revision,
                      boundaries: dim === "region" || !!v.region,
                    }),
                  }}
                  table={
                    <DataTable
                      testId="history-table"
                      caption={t.history.series.tableCaption}
                      rows={periods.map((p, i) => ({ p, i }))}
                      rowKey={(r) => r.p.period}
                      columns={[
                        {
                          key: "period",
                          header: granularity === "year" ? t.history.series.period : t.common.version,
                          render: (r) =>
                            granularity === "year"
                              ? r.p.period
                              : versionText(
                                  r.p.label && r.p.precision ? { label: r.p.label, precision: r.p.precision } : null,
                                ),
                        },
                        ...(granularity === "year"
                          ? [
                              {
                                key: "used",
                                header: t.history.series.versionUsed,
                                render: (r: { p: Point }) =>
                                  r.p.label ? fmtLabel(r.p.label) : t.history.series.noObservation,
                              },
                            ]
                          : []),
                        ...series.map((s, k) => ({
                          key: `s${k}`,
                          header: s.name,
                          numeric: true,
                          render: (r: { i: number }) =>
                            s.points[r.i]?.value === null ? t.common.noData : fmtInt(s.points[r.i]?.value),
                        })),
                      ]}
                    />
                  }
                >
                  <HistoryLineChart
                    ref={chartRef}
                    series={series}
                    gapIntervals={d.data.gap_intervals}
                    fillUntil={d.data.initial_fill.applies ? d.data.initial_fill.until_label : null}
                    unitShort={metricName(v.metric)}
                    granularity={granularity}
                    ariaLabel={`${title}. ${scope}`}
                  />
                </ChartFrame>
              </Stack>
            );
          }}
        </QueryBoundary>
      )}
    </Stack>
  );
}

// ------------------------------------------------------------------------------------------------
function TransitionsTab({ url, v, base }: TabProps) {
  const level = v.level as Level;
  const order = useMemo(() => new Map(base.snaps.map((s, i) => [s.label, i])), [base.snaps]);
  const a = v.a ?? base.snaps[base.snaps.length - 2]?.label ?? null;
  const b = v.b ?? base.latest?.label ?? null;
  const ordered = !!a && !!b && (order.get(a) ?? 0) < (order.get(b) ?? 0);
  const filters = { sport: v.sport, federation: v.federation, level: v.region ? level : null, region: v.region };
  const pair = useTransition({ revision: base.revision, a, b, ...filters }, ordered && !base.loading);
  const consecutiveParams = { revision: base.revision, from: v.from, to: v.to, ...filters };
  const consecutive = useTransitionsConsecutive(consecutiveParams, !base.loading && base.snaps.length > 1);
  const fieldRef = useRef<EChartHandle>(null);
  const consRef = useRef<EChartHandle>(null);
  const filterText = describeFilters(base.dims, {
    sports: v.sport,
    federations: v.federation,
    region: v.region,
    level,
  });
  const filtered = !!(v.sport.length || v.federation.length || v.region);
  return (
    <Stack gap="md">
      <Text className="sa-secondary">{t.history.transitions.lead}</Text>
      <section aria-label={t.filters.title} className="sa-surface" style={{ padding: 12 }}>
        <Group align="flex-end" gap="sm">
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
          <ContextFilters url={url} v={v} base={base} />
          <ClearFilters
            onClear={() => url.set({ a: null, b: null, sport: [], federation: [], region: null, from: null, to: null })}
            disabled={!(v.a || v.b || filtered)}
          />
        </Group>
      </section>
      {!ordered ? (
        <Notice
          color="orange"

          title={`⚠ ${base.snaps.length < 2 ? t.history.transitions.pickBoth : t.history.transitions.order}`}
        />
      ) : (
        <QueryBoundary query={pair} lines={6}>
          {(d, stale) => {
            const x = d.data;
            const fields = Object.entries(x.changed_by_field).map(([id, value]) => ({
              id,
              name: t.history.transitions.field[id] ?? id,
              value,
            }));
            const scope = `${t.figure.versions}: ${t.atlas.aVsB(versionText(d.a), versionText(d.b))} · ${t.figure.filters}: ${filterText}`;
            return (
              <Stack gap="md" aria-live="polite" className={stale ? "sa-stale" : undefined}>
                <Group justify="space-between" align="flex-start">
                  <Text size="sm" className="sa-secondary" data-testid="transition-scope">
                    {scope} · {t.history.transitions.days(fmtInt(x.days_between))}
                  </Text>
                  <CopyLinkButton
                    search={url.search({ ...v, revision: d.dataset_revision, a: x.a.label, b: x.b.label })}
                  />
                </Group>
                {x.gap && (
                  <Notice
                    color="gray"

                    title={`⚠ ${t.history.transitions.gap}`}
                    data-testid="transition-gap"
                  />
                )}
                {x.identical_files && <Notice color="gray" title={`ⓘ ${t.history.transitions.identical}`} />}
                <SimpleGrid cols={{ base: 2, sm: 3, md: 5 }} spacing="sm" data-testid="transition-kpis">
                  <Kpi
                    testId="tr-appeared"
                    label={t.history.transitions.appeared}
                    value={fmtSigned(x.appeared)}
                    help={t.history.transitions.help.appeared}
                  />
                  <Kpi
                    testId="tr-disappeared"
                    label={t.history.transitions.disappeared}
                    value={fmtSigned(-x.disappeared)}
                    help={t.history.transitions.help.disappeared}
                  />
                  <Kpi
                    testId="tr-changed"
                    label={t.history.transitions.changed}
                    value={fmtInt(x.changed)}
                    help={t.history.transitions.help.changed}
                  />
                  <Kpi
                    testId="tr-net"
                    label={t.history.transitions.net}
                    value={fmtSigned(x.net_change)}
                    help={t.history.transitions.help.net}
                    note={`${fmtInt(x.n_a)} → ${fmtInt(x.n_b)}`}
                  />
                  <Kpi
                    testId="tr-unresolved"
                    label={t.history.transitions.unresolved}
                    value={fmtInt(x.unresolved_a + x.unresolved_b)}
                    help={t.history.transitions.help.unresolved}
                  />
                  {filtered && (
                    <Kpi
                      testId="tr-moved-in"
                      label={t.history.transitions.movedIn}
                      value={fmtSigned(x.moved_in)}
                      help={t.history.transitions.help.moved}
                    />
                  )}
                  {filtered && (
                    <Kpi
                      testId="tr-moved-out"
                      label={t.history.transitions.movedOut}
                      value={fmtSigned(-x.moved_out)}
                      help={t.history.transitions.help.moved}
                    />
                  )}
                </SimpleGrid>
                <Text
                  size="sm"
                  className={x.balance_ok ? "sa-status-ok" : "sa-status-error"}
                  data-testid="transition-balance"
                >
                  {x.balance_ok ? `✓ ${t.history.transitions.balanceOk}` : `⚠ ${t.history.transitions.balanceBad}`}
                </Text>
                <ChartFrame
                  title={t.history.transitions.byField}
                  unit={t.unit.registrations}
                  scope={scope}
                  anchor="glossary"
                  testId="transition-fields"
                  exportSpec={{
                    filename: `sportatlas_transition_${x.a.label}_${x.b.label}`,
                    csvUrl: apiUrl("/export/transitions.csv", { revision: base.revision, a, b, ...filters }),
                    figure: () => (fieldRef.current?.figure() ? { body: fieldRef.current.figure()! } : null),
                    meta: figureMeta({
                      title: t.history.transitions.byField,
                      unit: t.unit.registrations,
                      version: t.atlas.aVsB(versionText(d.a), versionText(d.b)),
                      filters: filterText,
                      source: d.source,
                      revision: d.dataset_revision,
                    }),
                  }}
                  table={
                    <DataTable
                      caption={t.history.transitions.byField}
                      rows={fields}
                      rowKey={(r) => r.id}
                      columns={[
                        { key: "name", header: t.common.name, render: (r) => r.name },
                        {
                          key: "value",
                          header: t.history.transitions.changed,
                          numeric: true,
                          render: (r) => fmtInt(r.value),
                        },
                      ]}
                    />
                  }
                >
                  <RankBarChart
                    ref={fieldRef}
                    rows={fields}
                    unitShort={t.history.transitions.changed}
                    ariaLabel={`${t.history.transitions.byField}. ${scope}`}
                  />
                </ChartFrame>
              </Stack>
            );
          }}
        </QueryBoundary>
      )}
      <QueryBoundary query={consecutive} lines={6}>
        {(d, stale) => {
          const rows = d.data.map((x) => ({
            key: t.atlas.aVsB(fmtLabel(x.a.label), fmtLabel(x.b.label)),
            label: fmtLabel(x.b.label),
            up: x.appeared,
            down: x.disappeared,
            gap: x.gap,
            x,
          }));
          const scope = `${fmtLabel(d.range.from)} – ${fmtLabel(d.range.to)} · ${t.figure.filters}: ${filterText}`;
          return (
            <ChartFrame
              title={t.history.transitions.consecutive}
              unit={t.unit.registrations}
              scope={scope}
              note={t.history.transitions.consecutiveNote}
              anchor="coverage"
              warnings={d.warnings}
              stale={stale}
              testId="consecutive-frame"
              actions={
                <Group gap="xs" align="flex-end">
                  <SnapshotSelect
                    label={t.history.series.from}
                    snapshots={base.snaps}
                    value={v.from ?? base.snaps[0]?.label ?? null}
                    onChange={(l) => url.set({ from: l === base.snaps[0]?.label ? null : l })}
                    allowLatest={false}
                    testId="range-from"
                  />
                  <SnapshotSelect
                    label={t.history.series.to}
                    snapshots={base.snaps}
                    value={v.to}
                    onChange={(l) => url.set({ to: l })}
                    testId="range-to"
                  />
                </Group>
              }
              exportSpec={{
                filename: `sportatlas_transitions_${d.dataset_revision}`,
                csvUrl: apiUrl("/export/transitions_consecutive.csv", consecutiveParams),
                figure: () => (consRef.current?.figure() ? { body: consRef.current.figure()! } : null),
                meta: figureMeta({
                  title: t.history.transitions.consecutive,
                  unit: t.unit.registrations,
                  version: `${fmtLabel(d.range.from)} – ${fmtLabel(d.range.to)}`,
                  filters: filterText,
                  notes: [t.history.transitions.consecutiveNote, t.history.transitions.lead],
                  source: d.source,
                  revision: d.dataset_revision,
                }),
              }}
              table={
                <DataTable
                  testId="consecutive-table"
                  caption={t.history.transitions.consecutive}
                  rows={rows}
                  rowKey={(r) => r.key}
                  columns={[
                    {
                      key: "pair",
                      header: t.history.transitions.pair,
                      render: (r) => `${r.key}${r.gap ? ` (${t.history.transitions.gapMark})` : ""}`,
                    },
                    {
                      key: "appeared",
                      header: t.history.transitions.appeared,
                      numeric: true,
                      render: (r) => fmtInt(r.x.appeared),
                    },
                    {
                      key: "disappeared",
                      header: t.history.transitions.disappeared,
                      numeric: true,
                      render: (r) => fmtInt(r.x.disappeared),
                    },
                    {
                      key: "changed",
                      header: t.history.transitions.changed,
                      numeric: true,
                      render: (r) => fmtInt(r.x.changed),
                    },
                    {
                      key: "net",
                      header: t.history.transitions.net,
                      numeric: true,
                      render: (r) => fmtSigned(r.x.net_change),
                    },
                  ]}
                />
              }
            >
              <DivergingBarChart
                ref={consRef}
                rows={rows}
                upName={t.history.transitions.appeared}
                downName={t.history.transitions.disappeared}
                gapName={t.history.transitions.gapMark}
                ariaLabel={`${t.history.transitions.consecutive}. ${scope}`}
              />
            </ChartFrame>
          );
        }}
      </QueryBoundary>
    </Stack>
  );
}

// ------------------------------------------------------------------------------------------------
function EventsTab({ url, v, base }: TabProps) {
  const level = v.level as Level;
  const deletions = v.type === "deletions";
  const granularity = v.granularity === "month" ? "month" : "year";
  const params = {
    revision: base.revision,
    type: v.type,
    granularity,
    sport: v.sport,
    federation: v.federation,
    level: !deletions && v.region ? level : null,
    region: deletions ? null : v.region,
  };
  const events = useEvents(params, !base.loading);
  const chartRef = useRef<EChartHandle>(null);
  const filterText = describeFilters(base.dims, {
    sports: v.sport,
    federations: v.federation,
    region: deletions ? null : v.region,
    level,
  });
  return (
    <Stack gap="md">
      <section aria-label={t.filters.title} className="sa-surface" style={{ padding: 12 }}>
        <Group align="flex-end" gap="sm">
          <Segmented
            label={t.history.events.type}
            value={v.type}
            onChange={(type) => url.set({ type })}
            options={[
              { value: "registrations", label: t.history.events.registrations },
              { value: "deletions", label: t.history.events.deletions },
            ]}
            testId="event-type"
          />
          <Segmented
            label={t.history.events.granularity}
            value={granularity}
            onChange={(g) => url.set({ granularity: g })}
            options={[
              { value: "year", label: t.history.events.byYear },
              { value: "month", label: t.history.events.byMonth },
            ]}
            testId="event-granularity"
          />
          <ContextFilters url={url} v={v} base={base} region={!deletions} />
          <ClearFilters
            onClear={() => url.set({ sport: [], federation: [], region: null })}
            disabled={!(v.sport.length || v.federation.length || v.region)}
          />
        </Group>
        {deletions && (
          <Text size="sm" className="sa-secondary" mt={6} data-testid="no-geo-note">
            ⓘ {t.history.events.noGeo}
          </Text>
        )}
      </section>
      <QueryBoundary query={events} lines={8}>
        {(d, stale) => {
          const x = d.data;
          const title = deletions ? t.history.events.delTitle : t.history.events.regTitle;
          const unit = deletions ? t.unit.records : t.unit.registrations;
          const scope = `${t.figure.filters}: ${filterText}`;
          return (
            <Stack gap="md" aria-live="polite">
              <Group justify="space-between" align="flex-start">
                <Text className="sa-secondary" style={{ flex: "1 1 320px" }}>
                  {deletions ? t.history.events.delLead : t.history.events.regLead}
                </Text>
                <CopyLinkButton search={url.search({ ...v, revision: d.dataset_revision })} />
              </Group>
              {deletions && (
                <section aria-label={t.history.events.totalsTitle}>
                  <Text fw={600} mb={6}>
                    {t.history.events.totalsTitle}
                  </Text>
                  <SimpleGrid cols={{ base: 1, xs: 2, md: 4 }} spacing="sm" data-testid="deletion-totals">
                    <Kpi
                      testId="del-all"
                      label={t.history.events.allUnique}
                      value={fmtInt(x.totals.all_unique)}
                      note={t.history.events.allUniqueHelp}
                    />
                    <Kpi
                      testId="del-latest"
                      label={t.history.events.inLatest}
                      value={fmtInt(x.totals.in_latest_list)}
                      note={t.history.events.inLatestHelp}
                    />
                    <Kpi
                      testId="del-reliable"
                      label={t.history.events.reliable}
                      value={fmtInt(x.totals.reliable_date)}
                      note={t.history.events.reliableHelp}
                    />
                    <Kpi
                      testId="del-unreliable"
                      label={t.history.events.unreliable}
                      value={fmtInt(x.totals.unreliable_date)}
                      note={t.history.events.unreliableHelp}
                    />
                  </SimpleGrid>
                  {x.lists && (
                    <Text size="sm" className="sa-secondary" mt={6}>
                      {t.history.events.lists(
                        fmtInt(x.lists.count as number),
                        fmtLabel(x.lists.first_label as string),
                        fmtLabel(x.lists.latest_label as string),
                      )}
                    </Text>
                  )}
                </section>
              )}
              <ChartFrame
                title={title}
                unit={unit}
                scope={scope}
                anchor="glossary"
                warnings={d.warnings}
                stale={stale}
                testId="events-frame"
                exportSpec={{
                  filename: `sportatlas_events_${v.type}_${d.dataset_revision}`,
                  csvUrl: apiUrl("/export/events.csv", params),
                  figure: () => (chartRef.current?.figure() ? { body: chartRef.current.figure()! } : null),
                  meta: figureMeta({
                    title,
                    unit,
                    filters: filterText,
                    notes: [deletions ? t.history.events.delLead : t.history.events.regLead],
                    source: d.source,
                    revision: d.dataset_revision,
                  }),
                }}
                table={
                  <DataTable
                    testId="events-table"
                    caption={title}
                    rows={x.points}
                    rowKey={(p) => p.period}
                    columns={[
                      { key: "period", header: t.history.events.period, render: (p) => fmtPeriod(p.period) },
                      {
                        key: "value",
                        header: deletions ? t.history.events.withDate : t.metric.registrations,
                        numeric: true,
                        render: (p) => fmtInt(p.value),
                      },
                      ...(deletions
                        ? []
                        : [
                            {
                              key: "latest",
                              header: t.history.events.inLatestSnapshot,
                              numeric: true,
                              render: (p: (typeof x.points)[number]) => fmtInt(p.of_which_in_latest_snapshot),
                            },
                          ]),
                      {
                        key: "coverage",
                        header: t.history.events.coverageCol,
                        render: (p) => t.history.events.coverage[p.coverage] ?? p.coverage,
                      },
                    ]}
                  />
                }
              >
                <EventBarChart
                  ref={chartRef}
                  points={x.points}
                  unitShort={deletions ? t.history.events.records : t.metric.registrations}
                  fillUntil={x.initial_fill?.until_label ?? null}
                  ariaLabel={`${title}. ${scope}`}
                />
              </ChartFrame>
              {!deletions && x.totals.undated > 0 && (
                <Text size="sm" className="sa-secondary">
                  {t.history.events.undated(fmtInt(x.totals.undated))}
                </Text>
              )}
              {deletions && (
                <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
                  <Breakdown
                    title={t.history.events.byReason}
                    rows={(x.by_reason_category ?? []).map((r) => ({
                      id: String(r.id),
                      name: t.history.events.reason[String(r.id)] ?? String(r.id),
                      records: r.records,
                      reliable: r.reliable_date,
                    }))}
                    note={t.history.events.reasonNote}
                    testId="by-reason"
                  />
                  <Breakdown
                    title={t.history.events.byQuality}
                    rows={(x.by_date_quality ?? []).map((r) => ({
                      id: String(r.id),
                      name: t.history.events.quality[String(r.id)] ?? String(r.id),
                      records: r.records,
                      reliable: r.reliable_date,
                    }))}
                    testId="by-quality"
                  />
                  <Breakdown
                    title={t.history.events.bySport}
                    rows={(x.by_sport ?? []).map((r) => ({
                      id: String(r.id),
                      name: r.name ?? String(r.id),
                      records: r.records,
                      reliable: r.reliable_date,
                    }))}
                    testId="by-sport"
                  />
                </SimpleGrid>
              )}
              <WarningList warnings={[]} />
            </Stack>
          );
        }}
      </QueryBoundary>
    </Stack>
  );
}

function Breakdown({
  title,
  rows,
  note,
  testId,
}: {
  title: string;
  rows: { id: string; name: string; records: number; reliable: number }[];
  note?: string;
  testId: string;
}) {
  return (
    <section className="sa-surface" style={{ padding: 16 }} data-testid={testId}>
      <h3 style={{ margin: "0 0 8px", fontSize: 16 }}>{title}</h3>
      <DataTable
        caption={title}
        rows={rows}
        rowKey={(r) => r.id}
        maxHeight={320}
        columns={[
          { key: "name", header: t.common.name, render: (r) => r.name, sort: (r) => r.name },
          {
            key: "records",
            header: t.history.events.records,
            numeric: true,
            render: (r) => fmtInt(r.records),
            sort: (r) => r.records,
          },
          {
            key: "reliable",
            header: t.history.events.withDate,
            numeric: true,
            render: (r) => fmtInt(r.reliable),
            sort: (r) => r.reliable,
          },
        ]}
      />
      {note && (
        <Text size="sm" className="sa-secondary" mt={6}>
          {note}
        </Text>
      )}
    </section>
  );
}
