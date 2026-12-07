/** Filter controls. They only edit the URL state; the data is always recomputed by the server. */
import { Button, MultiSelect, SegmentedControl, Select, Stack, Text } from "@mantine/core";
import { useMemo } from "react";
import type { DimensionsOut, Level, SnapshotRow } from "../../api/types";
import { t } from "../../i18n/bg";
import { fmtLabel } from "../../lib/format";

type Dims = DimensionsOut["data"];

export function snapshotText(s: { label: string; precision: string }): string {
  return fmtLabel(s.label);
}

export function SnapshotSelect({
  label = t.filters.snapshot,
  snapshots,
  value,
  onChange,
  allowLatest = true,
  testId = "snapshot-select",
  disabledBefore,
  disabledAfter,
}: {
  label?: string;
  snapshots: SnapshotRow[];
  /** null = the newest version (nothing written to the URL). */
  value: string | null;
  onChange: (label: string | null) => void;
  allowLatest?: boolean;
  testId?: string;
  disabledBefore?: string | null;
  disabledAfter?: string | null;
}) {
  const data = useMemo(() => {
    const order = new Map(snapshots.map((s, i) => [s.label, i]));
    const lo = disabledBefore ? (order.get(disabledBefore) ?? -1) : -1;
    const hi = disabledAfter ? (order.get(disabledAfter) ?? Infinity) : Infinity;
    return [...snapshots].reverse().map((s) => ({
      value: s.label,
      label: snapshotText(s) + (s.precision === "month" ? "" : ""),
      disabled: (order.get(s.label) ?? 0) <= lo || (order.get(s.label) ?? 0) >= hi,
    }));
  }, [snapshots, disabledBefore, disabledAfter]);
  const latest = snapshots[snapshots.length - 1]?.label ?? null;
  return (
    <Select
      label={label}
      data={data}
      value={value ?? (allowLatest ? latest : null)}
      onChange={(v) => onChange(v === latest && allowLatest ? null : v)}
      allowDeselect={false}
      searchable
      nothingFoundMessage={t.filters.nothingFound}
      w={190}
      size="sm"
      data-testid={testId}
      comboboxProps={{ withinPortal: true }}
    />
  );
}

export function SportMultiSelect({
  dims,
  value,
  onChange,
  max = 50,
  label = t.filters.sports,
}: {
  dims: Dims | undefined;
  value: string[];
  onChange: (ids: string[]) => void;
  max?: number;
  label?: string;
}) {
  const data = useMemo(
    () =>
      (dims?.sports ?? [])
        .filter((s) => !s.unknown)
        .map((s) => ({ value: s.id, label: s.present ? s.name : `${s.name} (${t.filters.notInVersion})` })),
    [dims],
  );
  return (
    <MultiSelect
      label={label}
      data={data}
      value={value}
      onChange={(v) => onChange(v.slice(0, max))}
      placeholder={value.length ? undefined : t.filters.allSports}
      searchable
      clearable
      nothingFoundMessage={t.filters.nothingFound}
      maxValues={max}
      w={{ base: "100%", sm: 300 }}
      size="sm"
      data-testid="sport-select"
      comboboxProps={{ withinPortal: true }}
      hidePickedOptions
    />
  );
}

export function FederationMultiSelect({
  dims,
  value,
  onChange,
  max = 50,
  label = t.filters.federations,
}: {
  dims: Dims | undefined;
  value: string[];
  onChange: (ids: string[]) => void;
  max?: number;
  label?: string;
}) {
  const data = useMemo(
    () =>
      (dims?.federations ?? [])
        .filter((f) => f.id !== "000")
        .map((f) => ({ value: f.id, label: `${f.name} (${f.id})${f.present ? "" : ` – ${t.filters.notInVersion}`}` })),
    [dims],
  );
  return (
    <MultiSelect
      label={label}
      data={data}
      value={value}
      onChange={(v) => onChange(v.slice(0, max))}
      placeholder={value.length ? undefined : t.filters.allFederations}
      searchable
      clearable
      nothingFoundMessage={t.filters.nothingFound}
      maxValues={max}
      w={{ base: "100%", sm: 320 }}
      size="sm"
      data-testid="federation-select"
      comboboxProps={{ withinPortal: true }}
      hidePickedOptions
    />
  );
}

export function regionOptions(
  dims: Dims | undefined,
  level: Level,
  district?: string | null,
): { value: string; label: string }[] {
  if (!dims) return [];
  if (level === "district") return dims.districts.map((d) => ({ value: d.code, label: d.name }));
  const names = new Map(dims.districts.map((d) => [d.code, d.name]));
  return dims.municipalities
    .filter((m) => !district || m.district_code === district)
    .map((m) => ({
      value: m.code,
      label: `${m.name} (${t.level.districtOne} ${names.get(m.district_code) ?? m.district_code})`,
    }));
}

export function RegionSelect({
  dims,
  level,
  value,
  onChange,
  label = t.filters.regionFocus,
  district,
  testId = "region-select",
}: {
  dims: Dims | undefined;
  level: Level;
  value: string | null;
  onChange: (code: string | null) => void;
  label?: string;
  district?: string | null;
  testId?: string;
}) {
  const data = useMemo(() => regionOptions(dims, level, district), [dims, level, district]);
  return (
    <Select
      label={label}
      data={data}
      value={value}
      onChange={onChange}
      placeholder={t.filters.regionPlaceholder}
      searchable
      clearable
      nothingFoundMessage={t.filters.nothingFound}
      w={{ base: "100%", sm: 280 }}
      size="sm"
      data-testid={testId}
      comboboxProps={{ withinPortal: true }}
    />
  );
}

export function MetricSelect({
  value,
  onChange,
  metrics,
}: {
  value: string;
  onChange: (m: string) => void;
  metrics: readonly string[];
}) {
  return (
    <Select
      label={t.metric.label}
      data={metrics.map((m) => ({ value: m, label: (t.metric as Record<string, string>)[m] }))}
      value={value}
      onChange={(v) => v && onChange(v)}
      allowDeselect={false}
      w={220}
      size="sm"
      data-testid="metric-select"
      comboboxProps={{ withinPortal: true }}
    />
  );
}

export function Segmented({
  label,
  value,
  onChange,
  options,
  testId,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
  testId?: string;
}) {
  return (
    <Stack gap={2}>
      <Text size="sm" fw={500} id={`${testId}-label`}>
        {label}
      </Text>
      <SegmentedControl
        value={value}
        onChange={onChange}
        data={options}
        size="sm"
        aria-labelledby={`${testId}-label`}
        data-testid={testId}
      />
    </Stack>
  );
}

export function LevelSwitch({ value, onChange }: { value: Level; onChange: (l: Level) => void }) {
  return (
    <Segmented
      label={t.level.label}
      value={value}
      onChange={(v) => onChange(v as Level)}
      options={[
        { value: "district", label: t.level.district },
        { value: "municipality", label: t.level.municipality },
      ]}
      testId="level-switch"
    />
  );
}

export function ClearFilters({ onClear, disabled }: { onClear: () => void; disabled?: boolean }) {
  return (
    <Button variant="subtle" size="sm" onClick={onClear} disabled={disabled} data-testid="clear-filters">
      ✕ {t.filters.clear}
    </Button>
  );
}

/** Human-readable description of the applied filters, used in chart scopes and exports. */
export function describeFilters(
  dims: Dims | undefined,
  f: { sports?: string[]; federations?: string[]; region?: string | null; level?: string | null },
): string {
  const parts: string[] = [];
  const sport = new Map((dims?.sports ?? []).map((s) => [s.id, s.name]));
  const fed = new Map((dims?.federations ?? []).map((x) => [x.id, x.name]));
  if (f.sports?.length) parts.push(`${t.filters.sports}: ${f.sports.map((id) => sport.get(id) ?? id).join("; ")}`);
  if (f.federations?.length)
    parts.push(`${t.filters.federations}: ${f.federations.map((id) => fed.get(id) ?? id).join("; ")}`);
  if (f.region) {
    const name =
      f.level === "district"
        ? dims?.districts.find((d) => d.code === f.region)?.name
        : dims?.municipalities.find((m) => m.code === f.region)?.name;
    parts.push(`${f.level === "district" ? t.level.districtOne : t.level.municipalityOne}: ${name ?? f.region}`);
  }
  return parts.length ? parts.join(" · ") : t.figure.noFilters;
}
