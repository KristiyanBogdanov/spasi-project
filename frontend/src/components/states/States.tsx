/**
 * Six distinguishable states (SRS 2): loading, empty, zero, unknown, error, unavailable.
 * None of them relies on colour alone: each has an icon-like symbol and a text.
 */
import { Button, Group, Progress, Skeleton, Stack, Text, Title } from "@mantine/core";
import type { ReactNode } from "react";
import type { ApiError } from "../../api/client";
import type { Capabilities } from "../../api/types";
import { fmtInt } from "../../lib/format";
import { Notice } from "../common/Notice";
import { t } from "../../i18n/bg";

export function Loading({
  lines = 4,
  height = 16,
  label = t.states.loading,
}: {
  lines?: number;
  height?: number;
  label?: string;
}) {
  return (
    <Stack gap="xs" role="status" aria-live="polite" aria-busy="true" data-testid="state-loading">
      <Text size="sm" className="sa-secondary">
        {label}
      </Text>
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton key={i} height={height} width={`${92 - i * 9}%`} />
      ))}
    </Stack>
  );
}

export function EmptyState({ title = t.states.emptyTitle, children }: { title?: string; children?: ReactNode }) {
  return (
    <Notice color="gray" title={`∅ ${title}`} data-testid="state-empty">
      {children ?? t.states.emptyText}
    </Notice>
  );
}

export function ZeroState({ children }: { children?: ReactNode }) {
  return (
    <Notice color="gray" title={`0 · ${t.states.zeroTitle}`} data-testid="state-zero">
      {children ?? t.states.zeroText}
    </Notice>
  );
}

export function UnknownNote({ records }: { records: number }) {
  if (!records) return null;
  return (
    <Notice color="gray" title={`? ${t.states.unknownTitle}`} data-testid="state-unknown">
      {t.states.unknownText(fmtInt(records))}
    </Notice>
  );
}

export function errorText(error: ApiError | null | undefined): string {
  if (!error) return t.states.errorText;
  if (error.code === "network_error") return t.states.networkError;
  if (error.code === "rate_limited") return t.states.rateLimited;
  if (error.code === "no_published_data") return t.states.noPublished;
  if (error.status >= 500) return t.states.serverError;
  return t.states.errorText;
}

export function ErrorState({ error, onRetry }: { error?: ApiError | null; onRetry?: () => void }) {
  return (
    <Notice color="red" title={`⚠ ${t.states.errorTitle}`} role="alert" data-testid="state-error">
      <Stack gap="xs" align="flex-start">
        <Text size="sm">{errorText(error)}</Text>
        {onRetry && (
          <Button size="xs" variant="outline" onClick={onRetry}>
            {t.states.retry}
          </Button>
        )}
      </Stack>
    </Notice>
  );
}

export function Unavailable({ title = t.states.unavailableTitle, children }: { title?: string; children?: ReactNode }) {
  return (
    <Notice color="gray" title={`⦸ ${title}`} data-testid="state-unavailable">
      {children}
    </Notice>
  );
}

/** Progress of the initial load, shown while there is no published data. */
export function BootstrapProgress({ caps }: { caps: Capabilities | undefined }) {
  const b = caps?.bootstrap;
  const state = b?.state ?? null;
  const stepName = b?.step ? (t.bootstrap.steps[b.step] ?? b.step) : null;
  const progress = b?.progress as { done?: number; total?: number } | null | undefined;
  const pct = b?.step_no && b?.steps_total ? Math.round((100 * (b.step_no - 1)) / b.steps_total) : 0;
  const problem = state === "failed" || state === "incomplete" || state === "interrupted";
  return (
    <Stack gap="sm" className="sa-surface" p="lg" role="status" aria-live="polite" data-testid="bootstrap-progress">
      <Title order={2} size="h3">
        {t.bootstrap.title}
      </Title>
      <Text>{t.bootstrap.text}</Text>
      {!state && <Text className="sa-secondary">{t.bootstrap.waiting}</Text>}
      {state && b?.step_no && b?.steps_total && (
        <>
          <Group gap="xs">
            <Text fw={600}>{t.bootstrap.step(b.step_no, b.steps_total)}</Text>
            {stepName && <Text>· {stepName}</Text>}
            {progress?.total ? (
              <Text className="sa-secondary">({t.bootstrap.progress(progress.done ?? 0, progress.total)})</Text>
            ) : null}
          </Group>
          <Progress value={pct} aria-label={t.bootstrap.step(b.step_no, b.steps_total)} />
        </>
      )}
      {problem && (
        <Notice
          color="orange"

          title={`⚠ ${state === "failed" ? t.bootstrap.failed : state === "incomplete" ? t.bootstrap.incomplete : t.bootstrap.interrupted}`}
        >
          <Text size="sm" style={{ overflowWrap: "anywhere" }}>
            {b?.message}
          </Text>
        </Notice>
      )}
      <Text size="sm" className="sa-secondary">
        {t.bootstrap.hint}
      </Text>
    </Stack>
  );
}

interface QueryLike<T> {
  data: T | undefined;
  error: ApiError | null;
  isLoading: boolean;
  isPlaceholderData?: boolean;
  isFetching?: boolean;
  refetch: () => unknown;
}

/**
 * Loading -> skeleton; error -> message with retry; otherwise the children. While a new request is
 * running, the previous result is dimmed and announced as stale - it never looks like the new answer.
 */
export function QueryBoundary<T>({
  query,
  children,
  lines,
}: {
  query: QueryLike<T>;
  children: (data: T, stale: boolean) => ReactNode;
  lines?: number;
}) {
  if (query.isLoading && !query.data) return <Loading lines={lines} />;
  if (query.error && (!query.data || query.isPlaceholderData))
    return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  if (!query.data) return <Loading lines={lines} />;
  const stale = !!query.isPlaceholderData;
  return (
    <div aria-busy={stale}>
      {stale && (
        <Text size="sm" className="sa-secondary" role="status" aria-live="polite" data-testid="state-stale">
          {t.common.stale}
        </Text>
      )}
      <div className={stale ? "sa-stale" : undefined}>{children(query.data, stale)}</div>
      {query.error && !stale && <ErrorState error={query.error} onRetry={() => query.refetch()} />}
    </div>
  );
}
