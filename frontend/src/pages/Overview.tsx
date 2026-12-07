/** Overview (FR-D01..D04): six indicators, top categories, top districts, one national line. Nothing else. */
import { Button, Group, SimpleGrid, Stack } from "@mantine/core";
import { useRef } from "react";
import { Link, useNavigate } from "react-router-dom";
import { apiUrl } from "../api/client";
import { useOverview } from "../api/queries";
import type { RankRow } from "../api/types";
import { useApp } from "../app/AppContext";
import { ChartFrame } from "../components/charts/ChartFrame";
import { HistoryLineChart, RankBarChart } from "../components/charts/Charts";
import type { EChartHandle } from "../components/charts/EChart";
import { CopyLinkButton, InvalidParams, Kpi, PageHeader } from "../components/common/Common";
import { SnapshotSelect } from "../components/filters/Filters";
import { BootstrapProgress, ErrorState, Loading, QueryBoundary } from "../components/states/States";
import { DataTable } from "../components/tables/DataTable";
import { t } from "../i18n/bg";
import { fmtInt, fmtLabel, fmtPct } from "../lib/format";
import { carry, COMMON, useUrlState } from "../state/urlState";
import { figureMeta, useBase, versionText } from "./shared";

const SCHEMA = { ...COMMON };

function RankTable({ rows, caption, nameHeader }: { rows: RankRow[]; caption: string; nameHeader: string }) {
  return (
    <DataTable
      caption={caption}
      rows={rows}
      rowKey={(r) => r.id}
      columns={[
        { key: "name", header: nameHeader, render: (r) => r.name },
        { key: "registrations", header: t.metric.registrations, numeric: true, render: (r) => fmtInt(r.registrations) },
        { key: "share", header: t.common.share, numeric: true, render: (r) => fmtPct(r.share) },
      ]}
    />
  );
}

export function OverviewPage() {
  const url = useUrlState(SCHEMA);
  const { caps, capsLoading, capsError, hasData } = useApp();
  const base = useBase(url.values.snapshot);
  const overview = useOverview(base.revision, base.snapshotParam);
  const navigate = useNavigate();
  const sportsRef = useRef<EChartHandle>(null);
  const districtsRef = useRef<EChartHandle>(null);
  const historyRef = useRef<EChartHandle>(null);

  if (capsLoading && !caps) return <Loading />;
  if (capsError && !caps) return <ErrorState error={capsError} />;
  if (caps && !hasData) {
    // no published data yet: only the progress of the initial load is shown
    return (
      <Stack>
        <PageHeader title={t.overview.title} />
        <BootstrapProgress caps={caps} />
      </Stack>
    );
  }
  const keep = { snapshot: base.snapshotParam ?? "", revision: base.revision ?? "" };
  return (
    <Stack gap="md" data-testid="page-overview">
      <PageHeader title={t.overview.title} lead={t.overview.lead}>
        {overview.data && (
          <CopyLinkButton
            search={url.search({
              revision: overview.data.dataset_revision,
              snapshot: overview.data.snapshot?.label ?? null,
            })}
          />
        )}
      </PageHeader>
      <InvalidParams names={[...url.invalid, ...base.invalid]} />
      <Group align="flex-end">
        <SnapshotSelect
          snapshots={base.snaps}
          value={base.snapshotParam}
          onChange={(label) => url.set({ snapshot: label })}
        />
      </Group>
      <QueryBoundary query={overview} lines={8}>
        {(d, stale) => {
          const k = d.data.kpis;
          const version = versionText(d.snapshot);
          const scope = `${t.common.version}: ${version}`;
          const meta = (title: string, unit: string, notes: string[] = []) =>
            figureMeta({ title, unit, version, source: d.source, revision: d.dataset_revision, notes });
          return (
            <Stack gap="md" aria-live="polite">
              <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }} spacing="sm" data-testid="kpis">
                <Kpi
                  testId="kpi-registrations"
                  label={t.overview.kpi.registrations}
                  value={fmtInt(k.registrations)}
                  help={t.overview.help.registrations}
                />
                <Kpi
                  testId="kpi-entities"
                  label={t.overview.kpi.entities}
                  value={fmtInt(k.entities)}
                  help={t.overview.help.entities}
                  note={
                    k.entities_unknown > 0
                      ? t.overview.kpi.entitiesUnknown(fmtInt(k.entities_unknown))
                      : t.overview.kpi.entitiesAllKnown
                  }
                />
                <Kpi
                  testId="kpi-sports"
                  label={t.overview.kpi.sports}
                  value={fmtInt(k.diversity)}
                  help={t.overview.help.sports}
                />
                <Kpi
                  testId="kpi-federations"
                  label={t.overview.kpi.federations}
                  value={fmtInt(k.federations)}
                  help={t.overview.help.federations}
                />
                <Kpi
                  testId="kpi-municipalities-with"
                  label={t.overview.kpi.municipalitiesWith}
                  value={fmtInt(k.reach_municipalities)}
                  note={t.overview.kpi.municipalitiesOf(fmtInt(k.municipalities_total))}
                  help={t.overview.help.municipalitiesWith}
                />
                <Kpi
                  testId="kpi-municipalities-without"
                  label={t.overview.kpi.municipalitiesWithout}
                  value={fmtInt(k.municipalities_without)}
                  help={t.overview.help.municipalitiesWithout}
                />
              </SimpleGrid>

              <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
                <ChartFrame
                  title={t.overview.topSports}
                  unit={t.unit.registrations}
                  scope={scope}
                  anchor="glossary"
                  stale={stale}
                  testId="top-sports"
                  table={
                    <RankTable rows={d.data.top_sports} caption={t.overview.topSports} nameHeader={t.sports.category} />
                  }
                  exportSpec={{
                    filename: `sportatlas_top_sports_${d.snapshot?.label}`,
                    csvUrl: apiUrl("/export/overview_sports.csv", { ...keep }),
                    figure: () => (sportsRef.current?.figure() ? { body: sportsRef.current.figure()! } : null),
                    meta: meta(t.overview.topSports, t.unit.registrations),
                  }}
                  actions={
                    <Button
                      component={Link}
                      to={`/sports${carry(keep, ["snapshot", "revision"])}`}
                      size="xs"
                      variant="subtle"
                    >
                      {t.overview.allSports} →
                    </Button>
                  }
                >
                  <RankBarChart
                    ref={sportsRef}
                    rows={d.data.top_sports.map((r) => ({ id: r.id, name: r.name, value: r.registrations }))}
                    unitShort={t.metric.registrations}
                    ariaLabel={`${t.overview.topSports}. ${scope}`}
                    onSelect={(id) => navigate(`/sports/${id}${carry(keep, ["snapshot", "revision"])}`)}
                  />
                </ChartFrame>
                <ChartFrame
                  title={t.overview.topDistricts}
                  unit={t.unit.registrations}
                  scope={scope}
                  note={t.figure.seatNote}
                  anchor="glossary"
                  stale={stale}
                  testId="top-districts"
                  table={
                    <RankTable
                      rows={d.data.top_districts}
                      caption={t.overview.topDistricts}
                      nameHeader={t.level.districtOne}
                    />
                  }
                  exportSpec={{
                    filename: `sportatlas_top_districts_${d.snapshot?.label}`,
                    csvUrl: apiUrl("/export/overview_districts.csv", { ...keep }),
                    figure: () => (districtsRef.current?.figure() ? { body: districtsRef.current.figure()! } : null),
                    meta: meta(t.overview.topDistricts, t.unit.registrations, [t.figure.seatNote]),
                  }}
                  actions={
                    <Button
                      component={Link}
                      to={`/atlas${carry(keep, ["snapshot", "revision"])}`}
                      size="xs"
                      variant="subtle"
                    >
                      {t.overview.toAtlas} →
                    </Button>
                  }
                >
                  <RankBarChart
                    ref={districtsRef}
                    rows={d.data.top_districts.map((r) => ({ id: r.id, name: r.name, value: r.registrations }))}
                    unitShort={t.metric.registrations}
                    ariaLabel={`${t.overview.topDistricts}. ${scope}`}
                    onSelect={(id) =>
                      navigate(`/atlas${carry({ ...keep, region: id }, ["snapshot", "revision", "region"])}`)
                    }
                  />
                </ChartFrame>
              </SimpleGrid>

              <ChartFrame
                title={t.overview.history}
                unit={t.unit.registrations}
                scope={`${t.history.series.selected}: ${fmtLabel(d.snapshot?.label)}`}
                note={t.overview.historyNote}
                anchor="coverage"
                warnings={d.warnings}
                testId="national-history"
                table={
                  <DataTable
                    caption={t.overview.history}
                    rows={d.data.history.series[0]?.points ?? []}
                    rowKey={(p) => p.period}
                    columns={[
                      {
                        key: "label",
                        header: t.common.version,
                        render: (p) =>
                          versionText(p.label && p.precision ? { label: p.label, precision: p.precision } : null),
                      },
                      { key: "value", header: t.metric.registrations, numeric: true, render: (p) => fmtInt(p.value) },
                    ]}
                  />
                }
                exportSpec={{
                  filename: `sportatlas_history_${d.dataset_revision}`,
                  csvUrl: apiUrl("/export/overview_history.csv", { revision: keep.revision }),
                  figure: () => (historyRef.current?.figure() ? { body: historyRef.current.figure()! } : null),
                  meta: meta(t.overview.history, t.unit.registrations, [
                    t.figure.gapNote,
                    t.warnings.initial_fill_period,
                  ]),
                }}
              >
                <HistoryLineChart
                  ref={historyRef}
                  series={d.data.history.series}
                  gapIntervals={d.data.history.gap_intervals}
                  fillUntil={d.data.history.initial_fill.applies ? d.data.history.initial_fill.until_label : null}
                  selectedLabel={d.snapshot?.label}
                  unitShort={t.metric.registrations}
                  ariaLabel={`${t.overview.history}. ${t.overview.historyNote}`}
                />
              </ChartFrame>
            </Stack>
          );
        }}
      </QueryBoundary>
    </Stack>
  );
}
