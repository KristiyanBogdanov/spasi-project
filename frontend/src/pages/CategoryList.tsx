/** Sport categories and federations (FR-S01): two lists of two different dimensions. */
import { Anchor, Group, Stack, Tabs, Text } from "@mantine/core";
import { Link, useNavigate } from "react-router-dom";
import { apiUrl } from "../api/client";
import { useCategoryList } from "../api/queries";
import type { CategoryRow, Level } from "../api/types";
import {
  CopyLinkButton,
  ExportMenu,
  InvalidParams,
  MethodNote,
  PageHeader,
  WarningList,
} from "../components/common/Common";
import { ClearFilters, LevelSwitch, RegionSelect, SnapshotSelect } from "../components/filters/Filters";
import { QueryBoundary } from "../components/states/States";
import { DataTable, type Column } from "../components/tables/DataTable";
import { t } from "../i18n/bg";
import { fmtInt, fmtPct } from "../lib/format";
import { carry, checkMembership, COMMON, PATTERNS, useUrlState } from "../state/urlState";
import { setsOf, useBase, versionText } from "./shared";

const SCHEMA = {
  ...COMMON,
  level: { kind: "enum", values: ["district", "municipality"], default: "district" },
  region: { kind: "id", pattern: PATTERNS.region },
} as const;

export function ComparabilityBadge({ value }: { value: string }) {
  if (value === "stable") return null;
  const label =
    value === "scope_changed"
      ? t.sports.scopeChanged
      : value === "relabelled"
        ? t.sports.relabelled
        : t.sports.unreviewed;
  return (
    <span className="sa-flag" data-comparability={value}>
      ⚑ {label}
    </span>
  );
}

export function CategoryListPage({ kind }: { kind: "sport" | "federation" }) {
  const url = useUrlState(SCHEMA);
  const base = useBase(url.values.snapshot);
  const sets = setsOf(base.dims);
  const level = url.values.level as Level;
  const checked = checkMembership(
    { region: url.values.region },
    { region: level === "district" ? sets.district : sets.municipality },
  );
  const v = { ...url.values, ...checked.values };
  const navigate = useNavigate();
  const params = {
    revision: base.revision,
    snapshot: base.snapshotParam,
    level: v.region ? level : null,
    region: v.region,
  };
  const list = useCategoryList(kind, params);
  const keep = carry({ snapshot: base.snapshotParam ?? "", revision: base.revision ?? "" }, ["snapshot", "revision"]);
  const pathOf = (k: "sport" | "federation") => (k === "sport" ? "/sports" : "/federations");
  const columns: Column<CategoryRow>[] = [
    {
      key: "name",
      header: kind === "sport" ? t.sports.category : t.sports.federation,
      sort: (r) => r.name,
      render: (r) => (
        <>
          <Anchor component={Link} to={`${pathOf(kind)}/${r.id}${keep}`} size="sm">
            {r.name}
          </Anchor>
          <ComparabilityBadge value={r.comparability} />
        </>
      ),
    },
    ...(kind === "federation"
      ? [
          { key: "prefix", header: t.sports.prefix, sort: (r: CategoryRow) => r.id, render: (r: CategoryRow) => r.id },
          {
            key: "sport",
            header: t.sports.category,
            sort: (r: CategoryRow) => r.sport_name ?? "",
            render: (r: CategoryRow) => (
              <Anchor component={Link} to={`/sports/${r.sport_id}${keep}`} size="sm">
                {r.sport_name}
              </Anchor>
            ),
          },
        ]
      : []),
    {
      key: "registrations",
      header: t.sports.registrations,
      numeric: true,
      sort: (r) => r.registrations,
      render: (r) => fmtInt(r.registrations),
    },
    {
      key: "entities",
      header: t.sports.entities,
      numeric: true,
      sort: (r) => r.entities,
      render: (r) => fmtInt(r.entities),
    },
    {
      key: "share",
      header: t.sports.share,
      numeric: true,
      sort: (r) => r.share ?? null,
      render: (r) => fmtPct(r.share),
      help: v.region ? t.sports.shareHelpRegion : t.sports.shareHelpAll,
    },
    {
      key: "districts",
      header: t.sports.districts,
      numeric: true,
      sort: (r) => r.districts,
      render: (r) => fmtInt(r.districts),
    },
    {
      key: "municipalities",
      header: t.sports.municipalities,
      numeric: true,
      sort: (r) => r.municipalities,
      render: (r) => fmtInt(r.municipalities),
    },
  ];
  return (
    <Stack gap="md" data-testid={`page-${kind}s`}>
      <PageHeader title={t.sports.title} lead={t.sports.lead}>
        {list.data && (
          <CopyLinkButton
            search={url.search({
              ...v,
              revision: list.data.dataset_revision,
              snapshot: list.data.snapshot?.label ?? null,
            })}
          />
        )}
      </PageHeader>
      <InvalidParams names={[...url.invalid, ...base.invalid, ...checked.invalid]} />
      <Tabs value={kind} onChange={(k) => k && navigate(`${pathOf(k as "sport" | "federation")}${url.search()}`)}>
        <Tabs.List aria-label={t.sports.title}>
          <Tabs.Tab value="sport" data-testid="tab-sports">
            {t.sports.tabSports}
          </Tabs.Tab>
          <Tabs.Tab value="federation" data-testid="tab-federations">
            {t.sports.tabFederations}
          </Tabs.Tab>
        </Tabs.List>
      </Tabs>
      <section aria-label={t.filters.title} className="sa-surface" style={{ padding: 12 }}>
        <Group align="flex-end" gap="sm">
          <SnapshotSelect
            snapshots={base.snaps}
            value={base.snapshotParam}
            onChange={(l) => url.set({ snapshot: l })}
          />
          <LevelSwitch value={level} onChange={(l) => url.set({ level: l, region: null })} />
          <RegionSelect
            dims={base.dims}
            level={level}
            value={v.region}
            onChange={(code) => url.set({ region: code })}
            label={t.filters.region}
          />
          <ClearFilters
            onClear={() => url.set({ snapshot: null, region: null, level: "district" })}
            disabled={!(v.snapshot || v.region)}
          />
        </Group>
      </section>
      <QueryBoundary query={list} lines={10}>
        {(d, stale) => (
          <section className="sa-surface" style={{ padding: 16 }} aria-live="polite">
            <Group justify="space-between" mb="xs" align="flex-start">
              <Text size="sm" className="sa-secondary">
                {t.common.version}: {versionText(d.snapshot)} ·{" "}
                {v.region ? t.sports.shareHelpRegion : t.sports.shareHelpAll}
              </Text>
              <ExportMenu
                spec={{
                  filename: `sportatlas_${kind}s`,
                  csvUrl: apiUrl(`/export/${kind === "sport" ? "sports" : "federations"}.csv`, params),
                }}
              />
            </Group>
            <div className={stale ? "sa-stale" : undefined}>
              <DataTable
                testId="category-table"
                caption={kind === "sport" ? t.sports.tabSports : t.sports.tabFederations}
                rows={d.data}
                rowKey={(r) => r.id}
                columns={columns}
                searchText={(r) => `${r.name} ${r.canonical_name} ${r.id} ${r.sport_name ?? ""}`}
                searchLabel={kind === "sport" ? t.sports.searchSport : t.sports.searchFederation}
                initialSort={{ key: "registrations", desc: true }}
                maxHeight={640}
              />
            </div>
            <WarningList warnings={d.warnings} />
            <MethodNote anchor="normalization">{t.figure.seatNote}</MethodNote>
          </section>
        )}
      </QueryBoundary>
    </Stack>
  );
}
