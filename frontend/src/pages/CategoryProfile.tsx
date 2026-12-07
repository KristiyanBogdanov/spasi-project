/** Profile of a sport category or of a federation (FR-S02..S04). No claim about activity or a valid licence. */
import { Anchor, Button, Group, SimpleGrid, Stack, Text } from "@mantine/core";
import { useCallback, useMemo, useRef } from "react";
import { Link, useParams } from "react-router-dom";
import { apiUrl } from "../api/client";
import { useCategoryProfile, useGeometry } from "../api/queries";
import type { Level, RankRow } from "../api/types";
import { useApp } from "../app/AppContext";
import { ChartFrame } from "../components/charts/ChartFrame";
import { HistoryLineChart } from "../components/charts/Charts";
import type { EChartHandle } from "../components/charts/EChart";
import { CopyLinkButton, InvalidParams, Kpi, PageHeader } from "../components/common/Common";
import { LevelSwitch, SnapshotSelect } from "../components/filters/Filters";
import { ChoroplethMap, MapLegend, type MapHandle } from "../components/map/ChoroplethMap";
import { ErrorState, Loading, QueryBoundary, Unavailable, UnknownNote } from "../components/states/States";
import { DataTable } from "../components/tables/DataTable";
import { Notice } from "../components/common/Notice";
import { t } from "../i18n/bg";
import { classOf, sequentialScale } from "../lib/classBreaks";
import { fmtInt, fmtLabel, fmtPct } from "../lib/format";
import { mapLegend, type FeatureStyle } from "../lib/svgExport";
import { carry, COMMON, useUrlState } from "../state/urlState";
import { ComparabilityBadge } from "./CategoryList";
import { figureMeta, useBase, versionText } from "./shared";

const SCHEMA = {
  ...COMMON,
  level: { kind: "enum", values: ["district", "municipality"], default: "district" },
} as const;

function TopTable({ title, rows, header }: { title: string; rows: RankRow[]; header: string }) {
  return (
    <section className="sa-surface" style={{ padding: 16 }}>
      <h2 style={{ margin: "0 0 8px", fontSize: 18 }}>{title}</h2>
      <DataTable
        caption={title}
        rows={rows}
        rowKey={(r) => r.id}
        maxHeight={360}
        columns={[
          { key: "name", header, render: (r) => r.name },
          {
            key: "registrations",
            header: t.metric.registrations,
            numeric: true,
            render: (r) => fmtInt(r.registrations),
          },
          { key: "share", header: t.common.share, numeric: true, render: (r) => fmtPct(r.share) },
        ]}
      />
    </section>
  );
}

export function CategoryProfilePage({ kind }: { kind: "sport" | "federation" }) {
  const { id } = useParams();
  const url = useUrlState(SCHEMA);
  const { fixture } = useApp();
  const base = useBase(url.values.snapshot);
  const level = url.values.level as Level;
  const params = { revision: base.revision, snapshot: base.snapshotParam, level };
  const profile = useCategoryProfile(kind, id, params);
  const geo = useGeometry(level, base.revision);
  const mapRef = useRef<MapHandle>(null);
  const historyRef = useRef<EChartHandle>(null);
  const listPath = kind === "sport" ? "/sports" : "/federations";
  const keep = carry({ snapshot: base.snapshotParam ?? "", revision: base.revision ?? "" }, ["snapshot", "revision"]);
  const and = (extra: string) => (keep ? `${keep}&${extra}` : `?${extra}`);

  const rows = profile.data?.data.regions;
  const byCode = useMemo(() => new Map((rows ?? []).map((r) => [r.code, r])), [rows]);
  const scale = useMemo(() => sequentialScale((rows ?? []).map((r) => r.value)), [rows]);
  const styleOf = useCallback(
    (code: string): FeatureStyle => {
      const row = byCode.get(code);
      if (!row) return { kind: "nodata" };
      if (row.value === 0) return { kind: "zero" };
      const cls = classOf(scale, row.value);
      return cls ? { kind: "class", cls } : { kind: "nodata" };
    },
    [byCode, scale],
  );
  const tooltipOf = useCallback(
    (code: string, name: string) => `${name}\n${t.metric.registrations}: ${fmtInt(byCode.get(code)?.value ?? null)}`,
    [byCode],
  );

  if (profile.error?.code === "not_found") {
    return (
      <Stack>
        <PageHeader title={t.app.notFoundTitle} />
        <Unavailable title={t.app.notFoundTitle}>
          <Anchor component={Link} to={`${listPath}${keep}`}>
            {t.sports.profile.back}
          </Anchor>
        </Unavailable>
      </Stack>
    );
  }
  if (profile.isLoading && !profile.data) return <Loading lines={8} />;
  if (profile.error && !profile.data) return <ErrorState error={profile.error} onRetry={() => profile.refetch()} />;
  if (!profile.data) return <Loading />;
  const d = profile.data;
  const p = d.data;
  const stale = profile.isPlaceholderData;
  const version = versionText(d.snapshot);
  const levelName = level === "district" ? t.level.district.toLowerCase() : t.level.municipality.toLowerCase();
  const zeroLabel = p.unknown_geography_records > 0 ? t.atlas.zeroUnknown : t.atlas.zero;
  const mapTitle = t.sports.profile.mapTitle(p.name, levelName);
  const scopeChanged = p.comparability === "scope_changed" && p.label_changed_at;
  const marks =
    scopeChanged && p.label_changed_at
      ? [{ sortDate: p.label_changed_at.sort_date, label: t.sports.scopeChanged }]
      : undefined;
  const filterParam = kind === "sport" ? `sport=${p.id}` : `federation=${p.id}`;

  return (
    <Stack gap="md" data-testid={`page-${kind}-profile`} className={stale ? "sa-stale" : undefined}>
      <Anchor component={Link} to={`${listPath}${keep}`} size="sm">
        ← {t.sports.profile.back}
      </Anchor>
      <PageHeader
        title={p.name}
        lead={kind === "sport" ? t.sports.category : `${t.sports.federation} · ${t.sports.prefix} ${p.prefix}`}
      >
        <CopyLinkButton
          search={url.search({ ...url.values, revision: d.dataset_revision, snapshot: d.snapshot?.label ?? null })}
        />
      </PageHeader>
      <InvalidParams names={[...url.invalid, ...base.invalid]} />
      <Group align="flex-end" gap="sm">
        <SnapshotSelect snapshots={base.snaps} value={base.snapshotParam} onChange={(l) => url.set({ snapshot: l })} />
        <LevelSwitch value={level} onChange={(l) => url.set({ level: l })} />
        <Button component={Link} to={`/atlas${and(filterParam)}`} size="sm" variant="outline" data-testid="to-atlas">
          {t.sports.profile.toAtlas}
        </Button>
        <Button
          component={Link}
          to={`/history${and(`dim=${kind}&series=${p.id}`)}`}
          size="sm"
          variant="outline"
          data-testid="to-history"
        >
          {t.sports.profile.toHistory}
        </Button>
      </Group>
      {p.canonical_name !== p.name && (
        <Text size="sm" className="sa-secondary">
          {t.sports.profile.nameCol}: „{p.name}“ ({t.common.version} {fmtLabel(d.snapshot?.label)}) ·{" "}
          {t.sports.profile.lastVersion}: „{p.canonical_name}“
        </Text>
      )}
      {!p.present_in_snapshot && (
        <Notice
          color="gray"

          title={`ⓘ ${t.sports.profile.notInVersion(fmtLabel(d.snapshot?.label))}`}
          data-testid="not-in-version"
        />
      )}
      {scopeChanged && p.label_changed_at && (
        <Notice
          color="orange"

          title={`⚑ ${t.sports.profile.scopeNote(fmtLabel(p.label_changed_at.label))}`}
          data-testid="scope-note"
        >
          {p.note}
        </Notice>
      )}
      {!scopeChanged && p.note && (
        <Text size="sm" className="sa-secondary">
          <ComparabilityBadge value={p.comparability} /> {p.note}
        </Text>
      )}
      {kind === "federation" && (p.same_name_federations?.length ?? 0) > 0 && (
        <Notice color="gray" title={`ⓘ ${t.sports.profile.sameName}`} data-testid="same-name-note">
          <Text size="sm">{t.sports.profile.sameNameNote}</Text>
          <ul style={{ margin: "4px 0 0", paddingLeft: 20 }}>
            {p.same_name_federations!.map((f) => (
              <li key={f.id}>
                <Anchor component={Link} to={`/federations/${f.id}${keep}`} size="sm">
                  {f.name} ({t.sports.prefix} {f.id})
                </Anchor>{" "}
                – {t.sports.profile.seenBetween(fmtLabel(f.first_snapshot_label), fmtLabel(f.last_snapshot_label))}
              </li>
            ))}
          </ul>
        </Notice>
      )}

      <SimpleGrid cols={{ base: 1, xs: 2, md: 5 }} spacing="sm" data-testid="profile-kpis">
        <Kpi
          testId="kpi-registrations"
          label={t.sports.profile.kpiReg}
          value={fmtInt(p.kpis.registrations)}
          help={t.metricHelp.registrations}
        />
        <Kpi
          testId="kpi-entities"
          label={t.sports.profile.kpiEnt}
          value={fmtInt(p.kpis.entities)}
          help={t.metricHelp.entities}
          note={
            p.kpis.entities_unknown > 0 ? t.overview.kpi.entitiesUnknown(fmtInt(p.kpis.entities_unknown)) : undefined
          }
        />
        <Kpi
          testId="kpi-share"
          label={t.sports.profile.kpiShare}
          value={fmtPct(p.kpis.share)}
          help={t.sports.shareHelpAll}
        />
        <Kpi
          testId="kpi-municipalities"
          label={t.sports.profile.kpiMun}
          value={fmtInt(p.kpis.reach_municipalities)}
          note={t.sports.profile.ofTotal(fmtInt(p.kpis.municipalities_total))}
          help={t.metricHelp.reach_municipalities}
        />
        <Kpi
          testId="kpi-districts"
          label={t.sports.profile.kpiDist}
          value={fmtInt(p.kpis.reach_districts)}
          note={t.sports.profile.ofTotal(fmtInt(p.kpis.districts_total))}
          help={t.metricHelp.reach_districts}
        />
      </SimpleGrid>

      <ChartFrame
        title={mapTitle}
        unit={t.unit.registrations}
        scope={`${t.figure.version}: ${version}`}
        note={`${t.atlas.boundariesNote} ${t.figure.seatNote}${fixture ? ` ${t.atlas.fixtureGeo}` : ""}`}
        anchor="geography"
        testId="profile-map-frame"
        chartLabel={t.common.map}
        exportSpec={{
          filename: `sportatlas_${kind}_${p.id}_${d.snapshot?.label}`,
          csvUrl: apiUrl(`/export/${kind}_profile.csv`, { ...params, id: p.id }),
          figure: () => {
            const body = mapRef.current?.figure();
            return body ? { body, legend: mapLegend(scale.classes, zeroLabel, null) } : null;
          },
          meta: figureMeta({
            title: mapTitle,
            unit: t.unit.registrations,
            version,
            notes: [t.figure.seatNote],
            source: d.source,
            revision: d.dataset_revision,
            boundaries: true,
          }),
        }}
        table={
          <DataTable
            testId="profile-regions-table"
            caption={mapTitle}
            rows={p.regions}
            rowKey={(r) => r.code}
            searchText={(r) => r.name}
            columns={[
              {
                key: "name",
                header: level === "district" ? t.level.districtOne : t.level.municipalityOne,
                sort: (r) => r.name,
                render: (r) => r.name,
              },
              {
                key: "value",
                header: t.metric.registrations,
                numeric: true,
                sort: (r) => r.value,
                render: (r) => fmtInt(r.value),
              },
              {
                key: "share",
                header: t.common.share,
                numeric: true,
                sort: (r) => r.share ?? null,
                render: (r) => fmtPct(r.share),
              },
            ]}
          />
        }
      >
        <Stack gap="xs">
          {geo.data ? (
            <ChoroplethMap
              ref={mapRef}
              geo={geo.data}
              styleOf={styleOf}
              tooltipOf={tooltipOf}
              selected={null}
              ariaLabel={t.atlas.mapAria(mapTitle)}
              height={400}
            />
          ) : (
            <QueryBoundary query={geo}>{() => <Loading />}</QueryBoundary>
          )}
          <MapLegend
            title={`${t.atlas.legend}: ${t.metric.registrations}`}
            classes={scale.classes}
            zeroLabel={zeroLabel}
          />
        </Stack>
      </ChartFrame>
      <UnknownNote records={p.unknown_geography_records} />

      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
        <TopTable title={t.sports.profile.topDistricts} rows={p.top_districts} header={t.level.districtOne} />
        <TopTable
          title={t.sports.profile.topMunicipalities}
          rows={p.top_municipalities}
          header={t.level.municipalityOne}
        />
      </SimpleGrid>

      <ChartFrame
        title={t.sports.profile.history}
        unit={t.unit.registrations}
        scope={p.name}
        note={
          scopeChanged && p.label_changed_at
            ? t.sports.profile.scopeNote(fmtLabel(p.label_changed_at.label))
            : t.overview.historyNote
        }
        anchor="coverage"
        warnings={d.warnings}
        testId="profile-history-frame"
        exportSpec={{
          filename: `sportatlas_${kind}_${p.id}_history`,
          figure: () => (historyRef.current?.figure() ? { body: historyRef.current.figure()! } : null),
          meta: figureMeta({
            title: `${t.sports.profile.history}: ${p.canonical_name}`,
            unit: t.unit.registrations,
            notes: [
              t.figure.gapNote,
              ...(scopeChanged && p.label_changed_at
                ? [t.sports.profile.scopeNote(fmtLabel(p.label_changed_at.label))]
                : []),
            ],
            source: d.source,
            revision: d.dataset_revision,
          }),
        }}
        table={
          <DataTable
            caption={t.sports.profile.history}
            rows={p.history}
            rowKey={(h) => h.label}
            columns={[
              { key: "label", header: t.common.version, render: (h) => versionText(h) },
              {
                key: "registrations",
                header: t.metric.registrations,
                numeric: true,
                render: (h) => fmtInt(h.registrations),
              },
              { key: "entities", header: t.metric.entities, numeric: true, render: (h) => fmtInt(h.entities) },
              {
                key: "mun",
                header: t.metric.reach_municipalities,
                numeric: true,
                render: (h) => fmtInt(h.reach_municipalities),
              },
            ]}
          />
        }
      >
        <HistoryLineChart
          ref={historyRef}
          series={[
            {
              id: p.id,
              name: "",
              points: p.history.map((h) => ({
                period: h.label,
                label: h.label,
                precision: h.precision,
                sort_date: h.sort_date,
                value: h.registrations,
                status: "observed",
                flags: [],
              })),
            },
          ]}
          gapIntervals={base.snapshotsQuery.data?.data.gap_intervals ?? []}
          selectedLabel={d.snapshot?.label}
          unitShort={t.metric.registrations}
          ariaLabel={`${t.sports.profile.history}: ${p.name}`}
          marks={marks}
        />
      </ChartFrame>

      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
        {kind === "sport" ? (
          <section className="sa-surface" style={{ padding: 16 }} data-testid="related-federations">
            <h2 style={{ margin: "0 0 4px", fontSize: 18 }}>{t.sports.profile.federations}</h2>
            <Text size="sm" className="sa-secondary" mb={8}>
              {t.sports.profile.federationsNote}
            </Text>
            <DataTable
              caption={t.sports.profile.federations}
              rows={p.federations ?? []}
              rowKey={(r) => r.id}
              maxHeight={320}
              columns={[
                {
                  key: "name",
                  header: t.sports.federation,
                  render: (r) => (
                    <Anchor component={Link} to={`/federations/${r.id}${keep}`} size="sm">
                      {r.name}
                    </Anchor>
                  ),
                },
                { key: "prefix", header: t.sports.prefix, render: (r) => r.id },
                {
                  key: "registrations",
                  header: t.metric.registrations,
                  numeric: true,
                  render: (r) => fmtInt(r.registrations),
                },
              ]}
            />
          </section>
        ) : (
          <section className="sa-surface" style={{ padding: 16 }} data-testid="federation-sport">
            <h2 style={{ margin: "0 0 4px", fontSize: 18 }}>{t.sports.profile.sportOf}</h2>
            {p.sport && (
              <Text>
                <Anchor component={Link} to={`/sports/${p.sport.id}${keep}`}>
                  {p.sport.name}
                </Anchor>
                <ComparabilityBadge value={p.sport.comparability} />
              </Text>
            )}
          </section>
        )}
        <section className="sa-surface" style={{ padding: 16 }} data-testid="name-history">
          <h2 style={{ margin: "0 0 4px", fontSize: 18 }}>{t.sports.profile.names}</h2>
          <Text size="sm" className="sa-secondary" mb={8}>
            {t.sports.profile.namesNote}
          </Text>
          <DataTable
            caption={t.sports.profile.names}
            rows={p.name_history}
            rowKey={(r) => `${r.label}:${r.first.label}`}
            maxHeight={320}
            columns={[
              { key: "label", header: t.sports.profile.nameCol, render: (r) => r.label },
              { key: "first", header: t.sports.profile.firstVersion, render: (r) => fmtLabel(r.first.label) },
              { key: "last", header: t.sports.profile.lastVersion, render: (r) => fmtLabel(r.last.label) },
              {
                key: "versions",
                header: t.sports.profile.versionsCol,
                numeric: true,
                render: (r) => fmtInt(r.versions),
              },
            ]}
          />
        </section>
      </SimpleGrid>

      <section className="sa-surface" style={{ padding: 16 }} data-testid="regions-without">
        <h2 style={{ margin: "0 0 4px", fontSize: 18 }}>
          {t.sports.profile.without} ({fmtInt(p.regions_without.length)})
        </h2>
        <Text size="sm" className="sa-secondary" mb={8}>
          {t.sports.profile.withoutNote}
        </Text>
        {p.regions_without.length === 0 ? (
          <Text size="sm">{t.sports.profile.withoutNone}</Text>
        ) : (
          <Text size="sm">{p.regions_without.map((r) => r.name).join(", ")}</Text>
        )}
      </section>
      <Text size="sm" className="sa-secondary">
        ⓘ {t.sports.profile.noActivityClaim}
      </Text>
    </Stack>
  );
}
