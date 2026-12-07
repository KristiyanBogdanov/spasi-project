/** Atlas (FR-A01..A08): choropleth map and table of districts or municipalities - always the same numbers. */
import { Button, Group, SegmentedControl, Stack, Text } from "@mantine/core";
import { useCallback, useMemo, useRef } from "react";
import { apiUrl } from "../api/client";
import { useGeometry, useRegions } from "../api/queries";
import type { Level, RegionRow } from "../api/types";
import { useApp } from "../app/AppContext";
import { ChartFrame } from "../components/charts/ChartFrame";
import { CopyLinkButton, InvalidParams, PageHeader } from "../components/common/Common";
import {
  ClearFilters,
  describeFilters,
  FederationMultiSelect,
  LevelSwitch,
  MetricSelect,
  RegionSelect,
  Segmented,
  SnapshotSelect,
  SportMultiSelect,
} from "../components/filters/Filters";
import { ChoroplethMap, MapLegend, type MapHandle } from "../components/map/ChoroplethMap";
import { RegionPanel } from "../components/map/RegionPanel";
import { Loading, QueryBoundary, UnknownNote, ZeroState } from "../components/states/States";
import { DataTable, type Column } from "../components/tables/DataTable";
import { t } from "../i18n/bg";
import { classOf, divergingScale, sequentialScale } from "../lib/classBreaks";
import { fmtInt, fmtLabel, fmtPct, fmtSigned, fmtSignedPct, trend } from "../lib/format";
import { mapLegend, type FeatureStyle } from "../lib/svgExport";
import { checkMembership, COMMON, METRICS_ATLAS, PATTERNS, useUrlState } from "../state/urlState";
import { figureMeta, setsOf, useBase, versionText } from "./shared";

const SCHEMA = {
  ...COMMON,
  level: { kind: "enum", values: ["district", "municipality"], default: "district" },
  metric: { kind: "enum", values: METRICS_ATLAS, default: "registrations" },
  sport: { kind: "list", pattern: PATTERNS.sport, max: 50 },
  federation: { kind: "list", pattern: PATTERNS.federation, max: 50 },
  region: { kind: "id", pattern: PATTERNS.region },
  district: { kind: "id", pattern: PATTERNS.region },
  mode: { kind: "enum", values: ["state", "change"], default: "state" },
  a: { kind: "id", pattern: PATTERNS.snapshot },
  b: { kind: "id", pattern: PATTERNS.snapshot },
  view: { kind: "enum", values: ["map", "table"], default: "map" },
} as const;

export function AtlasPage() {
  const url = useUrlState(SCHEMA);
  const { fixture } = useApp();
  const v0 = url.values;
  const base = useBase(v0.snapshot);
  const level = v0.level as Level;
  const sets = setsOf(base.dims);
  const checked = checkMembership(
    { sport: v0.sport, federation: v0.federation, region: v0.region, district: v0.district, a: v0.a, b: v0.b },
    {
      sport: sets.sport,
      federation: sets.federation,
      region: level === "district" ? sets.district : sets.municipality,
      district: sets.district,
      a: base.labels,
      b: base.labels,
    },
  );
  const v = { ...v0, ...checked.values };
  const invalid = [...url.invalid, ...base.invalid, ...checked.invalid];
  const change = v.mode === "change";
  const district = level === "municipality" ? v.district : null;

  // change mode: A and B default to the two newest versions; A must precede B
  const order = useMemo(() => new Map(base.snaps.map((s, i) => [s.label, i])), [base.snaps]);
  let a = v.a ?? base.snaps[base.snaps.length - 2]?.label ?? null;
  let b = v.b ?? base.latest?.label ?? null;
  if (change && a && b && (order.get(a) ?? 0) >= (order.get(b) ?? 0)) {
    if (!invalid.includes("a")) invalid.push("a");
    a = base.snaps[Math.max(0, (order.get(b) ?? 1) - 1)]?.label ?? null;
    if (a === b) b = base.latest?.label ?? null;
  }
  const canChange = base.snaps.length >= 2;

  const params = change
    ? {
        revision: base.revision,
        snapshot: a,
        b,
        level,
        metric: v.metric,
        sport: v.sport,
        federation: v.federation,
        district,
      }
    : {
        revision: base.revision,
        snapshot: base.snapshotParam,
        level,
        metric: v.metric,
        sport: v.sport,
        federation: v.federation,
        district,
      };
  const regions = useRegions(params, !base.loading && (!change || (!!a && !!b)));
  const geo = useGeometry(level, base.revision);
  const mapRef = useRef<MapHandle>(null);

  const data = regions.data;
  const byCode = useMemo(() => new Map((data?.data ?? []).map((r) => [r.code, r])), [data]);
  const scale = useMemo(() => {
    if (!data) return sequentialScale([]);
    return change ? divergingScale(data.data.map((r) => r.delta ?? 0)) : sequentialScale(data.data.map((r) => r.value));
  }, [data, change]);
  const features = useMemo(() => {
    if (!geo.data) return null;
    if (!district || !data) return geo.data;
    return { ...geo.data, features: geo.data.features.filter((f) => byCode.has(f.properties.code)) };
  }, [geo.data, district, data, byCode]);

  const metricName = (t.metric as Record<string, string>)[v.metric];
  const unit = (t.unit as Record<string, string>)[v.metric];
  const levelName = level === "district" ? t.level.district.toLowerCase() : t.level.municipality.toLowerCase();
  const unknownPresent = (data?.unknown_geography_records ?? 0) > 0;

  const styleOf = useCallback(
    (code: string): FeatureStyle => {
      const row = byCode.get(code);
      if (!row) return { kind: "nodata" };
      if (change) {
        const cls = classOf(scale, row.delta ?? 0);
        return cls ? { kind: "class", cls } : { kind: "nodata" };
      }
      if (row.value === 0) return { kind: "zero" };
      const cls = classOf(scale, row.value);
      return cls ? { kind: "class", cls } : { kind: "nodata" };
    },
    [byCode, change, scale],
  );
  const tooltipOf = useCallback(
    (code: string, name: string): string => {
      const row = byCode.get(code);
      if (!row) return `${name}\n${t.common.noData}`;
      if (change)
        return `${name}\n${fmtLabel(a)}: ${fmtInt(row.a)} → ${fmtLabel(b)}: ${fmtInt(row.b)}\n${trend(row.delta).symbol} ${fmtSigned(row.delta)} (${trend(row.delta).word})`;
      const zero = row.value === 0 ? ` – ${row.status === "zero" ? t.atlas.zero : t.atlas.zeroUnknown}` : "";
      return `${name}\n${metricName}: ${fmtInt(row.value)}${zero}`;
    },
    [byCode, change, a, b, metricName],
  );

  const select = useCallback((code: string | null) => url.set({ region: code }), [url]);
  const clear = () =>
    url.set({
      snapshot: null,
      level: "district",
      metric: "registrations",
      sport: [],
      federation: [],
      region: null,
      district: null,
      mode: "state",
      a: null,
      b: null,
      view: "map",
    });
  const dirty = !!(
    v.snapshot ||
    v.sport.length ||
    v.federation.length ||
    v.region ||
    v.district ||
    change ||
    v.metric !== "registrations" ||
    level !== "district"
  );

  const versionLine = change ? t.atlas.aVsB(fmtLabel(a), fmtLabel(b)) : versionText(data?.snapshot ?? base.snapshot);
  const filtersLine =
    describeFilters(base.dims, { sports: v.sport, federations: v.federation }) +
    (district
      ? ` · ${t.atlas.drillScope(base.dims?.districts.find((d) => d.code === district)?.name ?? district)}`
      : "");
  const title = change ? t.atlas.changeTitle(metricName, levelName) : t.atlas.mapTitle(metricName, levelName);
  const zeroLabel = unknownPresent ? t.atlas.zeroUnknown : t.atlas.zero;

  const columns: Column<RegionRow>[] = useMemo(() => {
    const cols: Column<RegionRow>[] = [
      {
        key: "name",
        header: level === "district" ? t.level.districtOne : t.level.municipalityOne,
        sort: (r) => r.name,
        render: (r) => (
          <button
            type="button"
            className="sa-row-button"
            onClick={() => select(r.code)}
            aria-pressed={v.region === r.code}
          >
            {r.name}
          </button>
        ),
      },
    ];
    if (change) {
      cols.push(
        {
          key: "a",
          header: `${t.atlas.colA} (${fmtLabel(a)})`,
          numeric: true,
          sort: (r) => r.a ?? null,
          render: (r) => fmtInt(r.a),
        },
        {
          key: "b",
          header: `${t.atlas.colB} (${fmtLabel(b)})`,
          numeric: true,
          sort: (r) => r.b ?? null,
          render: (r) => fmtInt(r.b),
        },
        {
          key: "delta",
          header: t.atlas.delta,
          numeric: true,
          sort: (r) => r.delta ?? null,
          render: (r) => `${trend(r.delta).symbol} ${fmtSigned(r.delta)}`,
        },
        {
          key: "delta_pct",
          header: t.atlas.deltaPct,
          numeric: true,
          sort: (r) => r.delta_pct ?? null,
          render: (r) =>
            r.delta_pct === null || r.delta_pct === undefined ? t.common.notApplicable : fmtSignedPct(r.delta_pct),
        },
      );
    } else {
      cols.push({
        key: "value",
        header: metricName,
        numeric: true,
        sort: (r) => r.value,
        render: (r) =>
          r.value === 0
            ? `0 – ${r.status === "zero" ? t.atlas.zero.slice(4) : t.atlas.zeroUnknown.slice(2)}`
            : fmtInt(r.value),
      });
      if (v.metric === "registrations")
        cols.push({
          key: "share",
          header: t.common.share,
          numeric: true,
          sort: (r) => r.share ?? null,
          render: (r) => fmtPct(r.share),
        });
    }
    return cols;
  }, [level, change, a, b, metricName, v.metric, v.region, select]);

  const keep = {
    snapshot: change ? b : base.snapshotParam,
    revision: base.revision,
    sport: v.sport,
    federation: v.federation,
  };
  const shareSearch = data
    ? url.search({
        ...v,
        revision: data.dataset_revision,
        snapshot: change ? null : (data.snapshot?.label ?? null),
        a: change ? a : null,
        b: change ? b : null,
      })
    : "";

  return (
    <Stack gap="md" data-testid="page-atlas">
      <PageHeader title={t.atlas.title} lead={t.atlas.lead}>
        {data && <CopyLinkButton search={shareSearch} />}
      </PageHeader>
      <InvalidParams names={invalid} />
      <section aria-label={t.filters.title} className="sa-surface" style={{ padding: 12 }}>
        <Group align="flex-end" gap="sm">
          <Segmented
            label={t.filters.mode}
            value={v.mode}
            onChange={(m) => url.set({ mode: m, a: null, b: null })}
            options={[
              { value: "state", label: t.filters.modeState },
              { value: "change", label: t.filters.modeChange },
            ]}
            testId="mode-switch"
          />
          {change ? (
            canChange && (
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
            )
          ) : (
            <SnapshotSelect
              snapshots={base.snaps}
              value={base.snapshotParam}
              onChange={(l) => url.set({ snapshot: l })}
            />
          )}
          <LevelSwitch value={level} onChange={(l) => url.set({ level: l, region: null, district: null })} />
          <MetricSelect value={v.metric} onChange={(m) => url.set({ metric: m })} metrics={METRICS_ATLAS} />
          <SportMultiSelect dims={base.dims} value={v.sport} onChange={(ids) => url.set({ sport: ids })} />
          <FederationMultiSelect
            dims={base.dims}
            value={v.federation}
            onChange={(ids) => url.set({ federation: ids })}
          />
          <RegionSelect dims={base.dims} level={level} value={v.region} onChange={select} district={district} />
          <ClearFilters onClear={clear} disabled={!dirty} />
        </Group>
        <Text size="xs" className="sa-secondary" mt={6}>
          {t.filters.scopeAnd} {t.atlas.mapKeyboard}
        </Text>
        {district && (
          <Group mt="xs" gap="xs">
            <Text size="sm" fw={600} data-testid="drill-scope">
              {t.atlas.drillScope(base.dims?.districts.find((d) => d.code === district)?.name ?? district)}
            </Text>
            <Button
              size="xs"
              variant="outline"
              onClick={() => url.set({ level: "district", district: null, region: district }, { push: true })}
              data-testid="drill-back"
            >
              ← {t.atlas.backToDistricts}
            </Button>
          </Group>
        )}
      </section>

      <QueryBoundary query={regions} lines={10}>
        {(d, stale) => (
          <Stack gap="md" aria-live="polite">
            {d.totals.registrations === 0 && !change && (
              <ZeroState>{v.sport.length || v.federation.length ? t.filters.incompatible : undefined}</ZeroState>
            )}
            <ChartFrame
              title={title}
              unit={unit}
              scope={`${change ? t.figure.versions : t.figure.version}: ${versionLine} · ${t.figure.filters}: ${filtersLine}`}
              note={`${t.atlas.boundariesNote} ${t.figure.seatNote}${fixture ? ` ${t.atlas.fixtureGeo}` : ""}`}
              anchor="geography"
              warnings={d.warnings}
              stale={stale}
              testId="atlas-frame"
              actions={
                <SegmentedControl
                  hiddenFrom="lg"
                  size="xs"
                  value={v.view}
                  onChange={(view) => url.set({ view })}
                  data={[
                    { value: "map", label: t.common.map },
                    { value: "table", label: t.common.table },
                  ]}
                  aria-label={t.common.view}
                  data-testid="atlas-view-switch"
                />
              }
              exportSpec={{
                filename: `sportatlas_atlas_${level}_${change ? `${a}_${b}` : (d.snapshot?.label ?? "")}`,
                csvUrl: apiUrl("/export/regions.csv", params),
                figure: () => {
                  const body = mapRef.current?.figure();
                  return body
                    ? {
                        body,
                        legend: mapLegend(scale.classes, change ? "" : zeroLabel, null).filter((l) => l.label !== ""),
                      }
                    : null;
                },
                meta: figureMeta({
                  title,
                  unit,
                  version: versionLine,
                  filters: filtersLine,
                  notes: [
                    ...(unknownPresent ? [t.figure.unknownNote(fmtInt(d.unknown_geography_records))] : []),
                    t.figure.seatNote,
                    t.warnings.historical_on_reference_boundaries,
                  ],
                  source: d.source,
                  revision: d.dataset_revision,
                  boundaries: true,
                }),
              }}
            >
              <div style={{ display: "flex", gap: 16, flexWrap: "wrap", alignItems: "flex-start" }}>
                <Stack
                  gap="xs"
                  style={{ flex: "3 1 420px", minWidth: 0 }}
                  visibleFrom={v.view === "map" ? undefined : "lg"}
                  data-testid="atlas-map-pane"
                >
                  {features ? (
                    <ChoroplethMap
                      ref={mapRef}
                      geo={features}
                      styleOf={styleOf}
                      tooltipOf={tooltipOf}
                      selected={v.region}
                      onSelect={select}
                      ariaLabel={t.atlas.mapAria(title)}
                    />
                  ) : (
                    <QueryBoundary query={geo}>{() => <Loading />}</QueryBoundary>
                  )}
                  <MapLegend
                    title={`${t.atlas.legend}: ${change ? t.atlas.delta : metricName}`}
                    classes={scale.classes}
                    zeroLabel={change ? null : zeroLabel}
                  />
                </Stack>
                <Stack
                  gap="xs"
                  style={{ flex: change ? "1 1 100%" : "2 1 320px", minWidth: 0 }}
                  visibleFrom={v.view === "table" ? undefined : "lg"}
                  data-testid="atlas-table-pane"
                >
                  <DataTable
                    testId="atlas-table"
                    caption={t.atlas.tableCaption(levelName)}
                    rows={d.data}
                    columns={columns}
                    rowKey={(r) => r.code}
                    tieBreak={(r) => r.code}
                    searchText={(r) => r.name}
                    selectedKey={v.region}
                    maxHeight={470}
                    footer={
                      <>
                        <tr data-row="unknown">
                          <td>{t.atlas.unknownRow}</td>
                          {change ? (
                            <>
                              <td className="num">{fmtInt(d.unknown.value)}</td>
                              <td className="num">{fmtInt(d.unknown_b?.value)}</td>
                              <td className="num">{fmtSigned((d.unknown_b?.value ?? 0) - d.unknown.value)}</td>
                              <td className="num">{t.common.notApplicable}</td>
                            </>
                          ) : (
                            <>
                              <td className="num" data-testid="unknown-value">
                                {fmtInt(v.metric === "registrations" ? d.unknown_geography_records : d.unknown.value)}
                              </td>
                              {v.metric === "registrations" && (
                                <td className="num">
                                  {fmtPct(
                                    d.totals.registrations
                                      ? (100 * d.unknown_geography_records) / d.totals.registrations
                                      : null,
                                  )}
                                </td>
                              )}
                            </>
                          )}
                        </tr>
                        <tr data-row="total">
                          <td>{t.common.total}</td>
                          {change ? (
                            <>
                              <td className="num">{fmtInt(d.totals.a)}</td>
                              <td className="num">{fmtInt(d.totals.b)}</td>
                              <td className="num" data-testid="total-delta">
                                {fmtSigned(d.totals.delta)}
                              </td>
                              <td className="num">
                                {d.totals.delta_pct === null || d.totals.delta_pct === undefined
                                  ? t.common.notApplicable
                                  : fmtSignedPct(d.totals.delta_pct)}
                              </td>
                            </>
                          ) : (
                            <>
                              <td className="num" data-testid="total-value">
                                {fmtInt(d.totals.value)}
                              </td>
                              {v.metric === "registrations" && (
                                <td className="num">{fmtPct(d.totals.registrations ? 100 : null)}</td>
                              )}
                            </>
                          )}
                        </tr>
                      </>
                    }
                  />
                </Stack>
              </div>
            </ChartFrame>
            <UnknownNote records={d.unknown_geography_records} />
            {v.region ? (
              <RegionPanel
                level={level}
                code={v.region}
                params={{
                  revision: base.revision,
                  snapshot: change ? b : base.snapshotParam,
                  sport: v.sport,
                  federation: v.federation,
                }}
                keep={keep}
                gaps={base.snapshotsQuery.data?.data.gap_intervals ?? []}
                onDrill={() => url.set({ level: "municipality", district: v.region, region: null }, { push: true })}
              />
            ) : (
              <Text size="sm" className="sa-secondary" data-testid="region-panel-empty">
                {t.atlas.panel.empty}
              </Text>
            )}
          </Stack>
        )}
      </QueryBoundary>
    </Stack>
  );
}
