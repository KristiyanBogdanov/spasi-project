/**
 * Frame around every chart and map: title, unit, scope (version and filters), limitation note, link to
 * the methodology, export menu and a "Table" switch - the table is the accessible twin of the figure.
 */
import { Group, SegmentedControl, Stack, Text } from "@mantine/core";
import { useId, useState, type ReactNode } from "react";
import type { ApiWarning } from "../../api/types";
import { t } from "../../i18n/bg";
import { ExportMenu, MethodNote, WarningList, type ExportSpec } from "../common/Common";

interface Props {
  title: string;
  unit?: string;
  scope?: string;
  note?: string;
  anchor: string;
  warnings?: ApiWarning[];
  exportSpec?: ExportSpec;
  /** Tabular alternative with the same values. */
  table?: ReactNode;
  children: ReactNode;
  stale?: boolean;
  actions?: ReactNode;
  /** Controlled view (the atlas keeps it in the URL). */
  view?: "chart" | "table";
  onViewChange?: (view: "chart" | "table") => void;
  chartLabel?: string;
  testId?: string;
  headingLevel?: 2 | 3;
}

export function ChartFrame({
  title,
  unit,
  scope,
  note,
  anchor,
  warnings,
  exportSpec,
  table,
  children,
  stale,
  actions,
  view,
  onViewChange,
  chartLabel = t.common.chart,
  testId,
  headingLevel = 2,
}: Props) {
  const [local, setLocal] = useState<"chart" | "table">("chart");
  const current = view ?? local;
  const id = useId();
  const Heading = headingLevel === 2 ? "h2" : "h3";
  return (
    <section className="sa-surface" style={{ padding: 16 }} aria-labelledby={id} data-testid={testId}>
      <Stack gap="xs">
        <Group justify="space-between" align="flex-start" gap="sm">
          <div style={{ minWidth: 0, flex: "1 1 260px" }}>
            <Heading id={id} style={{ margin: 0, fontSize: 18, fontWeight: 600 }}>
              {title}
            </Heading>
            {unit && (
              <Text size="sm" className="sa-secondary" data-testid="chart-unit">
                {t.figure.unit}: {unit}
              </Text>
            )}
            {scope && (
              <Text size="sm" className="sa-secondary" data-testid="chart-scope">
                {scope}
              </Text>
            )}
          </div>
          <Group gap="xs" align="center">
            {actions}
            {table && (
              <SegmentedControl
                size="xs"
                value={current}
                onChange={(v) => {
                  const next = v as "chart" | "table";
                  setLocal(next);
                  onViewChange?.(next);
                }}
                data={[
                  { value: "chart", label: chartLabel },
                  { value: "table", label: t.common.table },
                ]}
                aria-label={t.common.view}
                data-testid="view-switch"
              />
            )}
            {exportSpec && <ExportMenu spec={exportSpec} />}
          </Group>
        </Group>
        <div className={stale ? "sa-stale" : undefined} aria-busy={stale || undefined}>
          {/* both stay mounted so the figure can always be exported; only one is shown */}
          <div hidden={current !== "chart"}>{children}</div>
          {table && <div hidden={current !== "table"}>{table}</div>}
        </div>
        <WarningList warnings={warnings} />
        <MethodNote anchor={anchor}>{note}</MethodNote>
      </Stack>
    </section>
  );
}
