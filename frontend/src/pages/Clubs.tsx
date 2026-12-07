/**
 * Conditional catalogue (L-02). Rows are registrations of one version with the allowed fields only.
 * The search text lives in component state: it is never written to the URL and never logged.
 */
import { Anchor, Group, Pagination, Select, Stack, Text, TextInput } from "@mantine/core";
import { useEffect, useState } from "react";
import { useClubs } from "../api/queries";
import { useApp } from "../app/AppContext";
import { InvalidParams, PageHeader, sourceText } from "../components/common/Common";
import {
  ClearFilters,
  FederationMultiSelect,
  RegionSelect,
  SnapshotSelect,
  SportMultiSelect,
} from "../components/filters/Filters";
import { EmptyState, Loading, QueryBoundary, Unavailable } from "../components/states/States";
import { t } from "../i18n/bg";
import { fmtDate, fmtInt, fmtLabel } from "../lib/format";
import { checkMembership, COMMON, PATTERNS, useUrlState } from "../state/urlState";
import { setsOf, useBase } from "./shared";

const SCHEMA = {
  ...COMMON,
  sport: { kind: "list", pattern: PATTERNS.sport, max: 50 },
  federation: { kind: "list", pattern: PATTERNS.federation, max: 50 },
  district: { kind: "id", pattern: PATTERNS.region },
  municipality: { kind: "id", pattern: PATTERNS.region },
  sort: { kind: "enum", values: ["name", "-registration_date", "municipality"], default: "name" },
  page: { kind: "id", pattern: /^[1-9]\d{0,4}$/ },
} as const;

export function ClubsPage() {
  const { caps, catalog, capsLoading, revision } = useApp();
  const url = useUrlState(SCHEMA);
  const base = useBase(url.values.snapshot);
  const sets = setsOf(base.dims);
  const checked = checkMembership(
    {
      sport: url.values.sport,
      federation: url.values.federation,
      district: url.values.district,
      municipality: url.values.municipality,
    },
    { sport: sets.sport, federation: sets.federation, district: sets.district, municipality: sets.municipality },
  );
  const v = { ...url.values, ...checked.values };
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const id = setTimeout(() => setQ(text.trim().length >= 2 ? text.trim() : ""), 350);
    return () => clearTimeout(id);
  }, [text]);
  const page = Number(v.page ?? 1);
  const available = catalog && (!revision || revision === caps?.current_revision);
  const clubs = useClubs(
    {
      revision: base.revision,
      snapshot: base.snapshotParam,
      q,
      sport: v.sport,
      federation: v.federation,
      district: v.municipality ? null : v.district,
      municipality: v.municipality,
      sort: v.sort,
      page,
      page_size: 25,
    },
    available && !base.loading,
  );

  if (capsLoading && !caps) return <Loading />;
  if (!available) {
    return (
      <Stack gap="md" data-testid="page-clubs-disabled">
        <PageHeader title={t.clubs.title} />
        <Unavailable title={t.clubs.disabledTitle}>
          <Stack gap="xs">
            <Text size="sm">{catalog ? t.clubs.oldRevision : t.clubs.disabledText}</Text>
            <Anchor
              href="https://data.egov.bg/data/view/c922915a-3b2b-41ef-9dcc-a4d72c2263e7"
              target="_blank"
              rel="noopener noreferrer"
              size="sm"
            >
              {t.footer.dataset} ↗
            </Anchor>
          </Stack>
        </Unavailable>
      </Stack>
    );
  }
  const dirty = !!(text || v.sport.length || v.federation.length || v.district || v.municipality || v.snapshot);
  return (
    <Stack gap="md" data-testid="page-clubs">
      <PageHeader title={t.clubs.title} lead={t.clubs.lead} />
      <InvalidParams names={[...url.invalid, ...base.invalid, ...checked.invalid]} />
      <section aria-label={t.filters.title} className="sa-surface" style={{ padding: 12 }}>
        <Group align="flex-end" gap="sm">
          <TextInput
            label={t.clubs.q}
            description={t.clubs.qHint}
            value={text}
            onChange={(e) => {
              setText(e.currentTarget.value);
              if (v.page) url.set({ page: null });
            }}
            maxLength={80}
            w={{ base: "100%", sm: 320 }}
            type="search"
            autoComplete="off"
            data-testid="club-search"
          />
          <SnapshotSelect
            snapshots={base.snaps}
            value={base.snapshotParam}
            onChange={(l) => url.set({ snapshot: l, page: null })}
          />
          <SportMultiSelect dims={base.dims} value={v.sport} onChange={(ids) => url.set({ sport: ids, page: null })} />
          <FederationMultiSelect
            dims={base.dims}
            value={v.federation}
            onChange={(ids) => url.set({ federation: ids, page: null })}
          />
          <RegionSelect
            dims={base.dims}
            level="district"
            value={v.district}
            onChange={(code) => url.set({ district: code, municipality: null, page: null })}
            label={t.clubs.district}
            testId="district-select"
          />
          <RegionSelect
            dims={base.dims}
            level="municipality"
            district={v.district}
            value={v.municipality}
            onChange={(code) => url.set({ municipality: code, page: null })}
            label={t.clubs.municipality}
            testId="municipality-select"
          />
          <Select
            label={t.clubs.sort}
            data={[
              { value: "name", label: t.clubs.sortName },
              { value: "-registration_date", label: t.clubs.sortDate },
              { value: "municipality", label: t.clubs.sortMunicipality },
            ]}
            value={v.sort}
            onChange={(s) => s && url.set({ sort: s, page: null })}
            allowDeselect={false}
            w={260}
            size="sm"
          />
          <ClearFilters
            onClear={() => {
              setText("");
              url.set({
                snapshot: null,
                sport: [],
                federation: [],
                district: null,
                municipality: null,
                sort: "name",
                page: null,
              });
            }}
            disabled={!dirty}
          />
        </Group>
      </section>
      <QueryBoundary query={clubs} lines={10}>
        {(d, stale) => (
          <section className="sa-surface" style={{ padding: 16 }} aria-live="polite">
            <Text size="sm" mb={6} data-testid="clubs-notice">
              {t.clubs.notice(fmtLabel(d.snapshot?.label))} {t.clubs.official}:{" "}
              {d.source.dataset_url ? (
                <Anchor href={d.source.dataset_url} target="_blank" rel="noopener noreferrer" size="sm">
                  {sourceText(d.source)} ↗
                </Anchor>
              ) : (
                sourceText(d.source)
              )}
            </Text>
            <Text size="sm" fw={600} mb={6} role="status" data-testid="clubs-total">
              {t.clubs.total(fmtInt(d.total))}
            </Text>
            {d.total === 0 ? (
              <EmptyState>{t.clubs.none}</EmptyState>
            ) : (
              <div className={stale ? "sa-stale" : undefined}>
                <div className="sa-table-scroll" tabIndex={0} role="region" aria-label={t.clubs.tableCaption}>
                  <table data-testid="clubs-table">
                    <caption
                      style={{ captionSide: "top", textAlign: "left", padding: "6px 10px", fontSize: 13 }}
                      className="sa-secondary"
                    >
                      {t.clubs.tableCaption}
                    </caption>
                    <thead>
                      <tr>
                        <th scope="col">{t.clubs.name}</th>
                        <th scope="col">{t.clubs.sport}</th>
                        <th scope="col">{t.clubs.federation}</th>
                        <th scope="col">{t.clubs.district}</th>
                        <th scope="col">{t.clubs.municipality}</th>
                        <th scope="col">{t.clubs.settlement}</th>
                        <th scope="col">{t.clubs.date}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.data.map((r, i) => (
                        <tr key={`${d.page}-${i}`}>
                          <td>
                            {r.name_withheld ? <em>{t.clubs.withheld}</em> : (r.name ?? <em>{t.clubs.unavailable}</em>)}
                          </td>
                          <td>{r.sport ?? "–"}</td>
                          <td>{r.federation ?? "–"}</td>
                          <td>{r.district ?? t.common.unknown}</td>
                          <td>{r.municipality ?? t.common.unknown}</td>
                          <td>
                            {r.settlement ? `${r.settlement_kind ?? ""} ${r.settlement}`.trim() : t.common.unknown}
                          </td>
                          <td>{fmtDate(r.registration_date)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {d.pages > 1 && (
                  <Group mt="sm" justify="center">
                    <Pagination
                      total={d.pages}
                      value={d.page}
                      onChange={(p) => url.set({ page: p === 1 ? null : String(p) })}
                      size="sm"
                      getControlProps={(control) => ({ "aria-label": control })}
                      aria-label={t.clubs.page}
                    />
                  </Group>
                )}
              </div>
            )}
          </section>
        )}
      </QueryBoundary>
    </Stack>
  );
}
