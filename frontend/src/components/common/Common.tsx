/** Small shared pieces: KPI tile, notices, copy-link, export menu, method note, source line. */
import { Anchor, Button, Group, Menu, Paper, Stack, Text, Tooltip } from "@mantine/core";
import { useCallback, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import type { ApiWarning, Source } from "../../api/types";
import { Notice } from "./Notice";
import { t } from "../../i18n/bg";
import { downloadBlob, downloadUrl } from "../../lib/download";
import { composeFigure, svgToPng, type FigureMeta, type LegendItem } from "../../lib/svgExport";

/** One number with its definition available on hover AND on keyboard focus. */
export function Kpi({
  label,
  value,
  help,
  note,
  testId,
}: {
  label: string;
  value: string;
  help?: string;
  note?: ReactNode;
  testId?: string;
}) {
  return (
    <Paper className="sa-surface" p="md" data-testid={testId}>
      <Stack gap={4}>
        <Group gap={6} wrap="nowrap" align="center">
          <Text size="sm" className="sa-secondary" component="h3" m={0} fw={500}>
            {label}
          </Text>
          {help && (
            <Tooltip label={help} multiline w={280} withArrow events={{ hover: true, focus: true, touch: true }}>
              <button
                type="button"
                className="sa-row-button"
                style={{ textDecoration: "none" }}
                aria-label={`${label}: ${help}`}
              >
                ⓘ
              </button>
            </Tooltip>
          )}
        </Group>
        <Text fz={30} fw={600} lh={1.15} data-kpi-value>
          {value}
        </Text>
        {note && (
          <Text size="sm" className="sa-secondary">
            {note}
          </Text>
        )}
      </Stack>
    </Paper>
  );
}

export function InvalidParams({ names }: { names: string[] }) {
  const unique = [...new Set(names)];
  if (!unique.length) return null;
  return (
    <Notice color="orange" role="status" data-testid="invalid-params" title="⚠">
      {t.banners.invalidParams(unique.map((n) => `„${n}“`).join(", "))}
    </Notice>
  );
}

const HIDDEN_WARNINGS = new Set(["fixture_data", "degraded_revision"]); // shown once, as page-level banners

export function WarningList({ warnings, only }: { warnings: ApiWarning[] | undefined; only?: string[] }) {
  const list = (warnings ?? []).filter((w) => !HIDDEN_WARNINGS.has(w.code) && (!only || only.includes(w.code)));
  if (!list.length) return null;
  return (
    <Stack gap={2} data-testid="warnings">
      {list.map((w) => (
        <Text key={w.code} size="sm" className="sa-secondary" data-warning={w.code}>
          ⚠ {t.warnings[w.code] ?? w.message}
        </Text>
      ))}
    </Stack>
  );
}

export function MethodNote({ anchor, children }: { anchor: string; children?: ReactNode }) {
  return (
    <Text size="sm" className="sa-secondary">
      {children}{" "}
      <Anchor component={Link} to={`/methodology#${anchor}`} size="sm">
        {t.common.howComputed}
      </Anchor>
    </Text>
  );
}

export function sourceText(source: Source | undefined): string {
  if (!source) return "";
  const license = source.license?.includes("CC0") ? "CC0" : (source.license ?? "");
  return [source.publisher, license].filter(Boolean).join(", ");
}

export function SourceLine({ source, revision }: { source: Source | undefined; revision?: string }) {
  return (
    <Text size="xs" className="sa-secondary">
      {t.figure.source}: {sourceText(source)}
      {revision ? ` · ${t.figure.revision} ${revision}` : ""}
    </Text>
  );
}

/**
 * Copies a link that names the revision and the version explicitly, so it shows the same numbers
 * after a newer publication. `search` is prepared by the page (it knows its own parameters).
 */
export function CopyLinkButton({ search }: { search: string }) {
  const location = useLocation();
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const url = `${window.location.origin}${location.pathname}${search}`;
  const copy = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(url);
      setState("copied");
    } catch {
      setState("failed");
    }
    setTimeout(() => setState("idle"), 6000);
  }, [url]);
  return (
    <Stack gap={4} align="flex-start">
      <Tooltip label={t.share.hint} multiline w={280} withArrow>
        <Button variant="outline" size="xs" onClick={copy} data-testid="copy-link" data-share-url={url}>
          🔗 {t.share.copy}
        </Button>
      </Tooltip>
      <Text size="xs" role="status" aria-live="polite" className="sa-secondary" style={{ overflowWrap: "anywhere" }}>
        {state === "copied" ? `✓ ${t.share.copied}` : state === "failed" ? `${t.share.copyFailed} ${url}` : ""}
      </Text>
    </Stack>
  );
}

export interface FigureSpec {
  body: { inner: string; width: number; height: number };
  legend?: LegendItem[];
}

export interface ExportSpec {
  filename: string;
  csvUrl?: string;
  /** Builds the figure body from what is currently on screen; null when nothing can be drawn. */
  figure?: () => FigureSpec | null;
  meta?: FigureMeta;
}

export function ExportMenu({ spec }: { spec: ExportSpec }) {
  const [failed, setFailed] = useState(false);
  const build = useCallback(() => {
    const fig = spec.figure?.();
    if (!fig || !spec.meta) return null;
    return composeFigure(spec.meta, fig.body, fig.legend ?? []);
  }, [spec]);
  const saveSvg = useCallback(() => {
    const doc = build();
    if (!doc) return setFailed(true);
    setFailed(false);
    downloadBlob(new Blob([doc.svg], { type: "image/svg+xml;charset=utf-8" }), `${spec.filename}.svg`);
  }, [build, spec.filename]);
  const savePng = useCallback(async () => {
    const doc = build();
    if (!doc) return setFailed(true);
    try {
      downloadBlob(await svgToPng(doc.svg, doc.width, doc.height), `${spec.filename}.png`);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [build, spec.filename]);
  if (!spec.csvUrl && !spec.figure) return null;
  return (
    <Group gap="xs">
      <Menu position="bottom-end" withinPortal>
        <Menu.Target>
          <Button variant="outline" size="xs" data-testid="export-menu">
            ⬇ {t.export.menu}
          </Button>
        </Menu.Target>
        <Menu.Dropdown>
          {spec.csvUrl && (
            <Menu.Item onClick={() => downloadUrl(spec.csvUrl!)} data-testid="export-csv">
              {t.export.csv}
            </Menu.Item>
          )}
          {spec.figure && (
            <Menu.Item onClick={saveSvg} data-testid="export-svg">
              {t.export.svg}
            </Menu.Item>
          )}
          {spec.figure && (
            <Menu.Item onClick={savePng} data-testid="export-png">
              {t.export.png}
            </Menu.Item>
          )}
        </Menu.Dropdown>
      </Menu>
      {failed && (
        <Text size="xs" role="alert" className="sa-status-error">
          ⚠ {t.export.failed}
        </Text>
      )}
    </Group>
  );
}

export function PageHeader({ title, lead, children }: { title: string; lead?: string; children?: ReactNode }) {
  return (
    <Stack gap={4} mb="md">
      <Group justify="space-between" align="flex-start" gap="sm">
        <div>
          <h1 id="main-content" tabIndex={-1} style={{ margin: 0, fontSize: 26, fontWeight: 600, outline: "none" }}>
            {title}
          </h1>
          {lead && <Text className="sa-secondary">{lead}</Text>}
        </div>
        {children}
      </Group>
    </Stack>
  );
}
