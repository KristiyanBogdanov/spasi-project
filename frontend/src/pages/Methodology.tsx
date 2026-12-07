/** Data and methodology (FR-M01..M04): source, coverage, glossary, normalisation, geography, limits, status. */
import { Anchor, Stack, Text } from "@mantine/core";
import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { apiUrl } from "../api/client";
import { useMetadata, useSnapshots, useStatus } from "../api/queries";
import { useApp } from "../app/AppContext";
import { ExportMenu, PageHeader } from "../components/common/Common";
import { QueryBoundary } from "../components/states/States";
import { DataTable } from "../components/tables/DataTable";
import { t } from "../i18n/bg";
import { methodologyText as m } from "../i18n/methodology";
import { fmtDate, fmtDateTime, fmtInt, fmtLabel } from "../lib/format";
import { versionText } from "./shared";

const STATUS_TEXT: Record<string, { symbol: string; text: string; cls: string }> = {
  ok: { symbol: "✓", text: "в ред", cls: "sa-status-ok" },
  degraded: { symbol: "⚠", text: "с ограничения (деградирано)", cls: "sa-status-warn" },
  error: { symbol: "✕", text: "грешка при последната проверка", cls: "sa-status-error" },
  disabled: { symbol: "⦸", text: "изключено", cls: "sa-status-off" },
  bootstrapping: { symbol: "…", text: "първоначално зареждане", cls: "sa-status-off" },
};
const RUN_STATUS: Record<string, string> = {
  ok: "успешно – публикувани нови данни",
  no_change: "проверено – няма нови данни",
  degraded: "с ограничения",
  error: "грешка",
  running: "изпълнява се",
  skipped: "пропуснато",
};
const VALIDATION: Record<string, string> = {
  accepted: "приет",
  quarantined: "в карантина",
  reviewed_exclusion: "прегледано изключение",
  pending: "неизтеглен",
  missing: "вече не е в портала",
};
const REASON: Record<string, string> = {
  content_matches_other_type: "съдържанието е от другия вид файл",
  missing_required_columns: "липсват задължителни колони",
  html_instead_of_csv: "върната е уеб страница вместо файл",
  unparseable_csv: "файлът не може да се прочете",
  row_drop_vs_previous_snapshot: "рязък спад на редовете спрямо предходната версия",
  rows_with_wrong_field_count: "редове с грешен брой полета",
  vanished_from_listing: "ресурсът вече не е в списъка на портала",
  transport: "неуспешно изтегляне",
  not_downloaded: "не е изтеглен",
  unrecognized_title: "неразпознато заглавие",
  no_date_in_title: "няма дата в заглавието",
  superseded_same_label: "заменен от по-нов ресурс със същото заглавие",
  no_data_rows: "няма редове с данни",
  empty_body: "празен отговор",
};
const KIND: Record<string, string> = {
  active: "основен регистър",
  deleted: "списък на заличените",
  other: "друг",
  unknown: "неразпознат",
};

function Section({ id, title, children }: { id: string; title: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={`${id}-h`}>
      <h2 id={id} style={{ fontSize: 21 }}>
        <span id={`${id}-h`}>{title}</span>
      </h2>
      {children}
    </section>
  );
}

const Paragraphs = ({ items }: { items: string[] }) => (
  <>
    {items.map((p) => (
      <p key={p.slice(0, 40)}>{p}</p>
    ))}
  </>
);

export function MethodologyPage() {
  const { revision } = useApp();
  const meta = useMetadata(revision);
  const snaps = useSnapshots(revision);
  const status = useStatus();
  const location = useLocation();
  // deep links to a section (#glossary …) work after the dynamic parts have rendered
  useEffect(() => {
    if (!location.hash) return;
    const el = document.getElementById(location.hash.slice(1));
    if (el) el.scrollIntoView({ block: "start" });
  }, [location.hash, meta.data, snaps.data]);
  const s = t.methodology.sections;
  return (
    <Stack gap="xs" data-testid="page-methodology" className="sa-prose">
      <PageHeader title={t.methodology.title} lead={t.methodology.lead} />
      <nav aria-label={t.methodology.toc} className="sa-surface" style={{ padding: 12 }}>
        <Text fw={600} size="sm">
          {t.methodology.toc}
        </Text>
        <ul style={{ margin: "4px 0 0", paddingLeft: 20, columns: "2 260px" }}>
          {Object.entries(s).map(([id, title]) => (
            <li key={id}>
              <Anchor href={`#${id}`} size="sm">
                {title}
              </Anchor>
            </li>
          ))}
        </ul>
      </nav>

      <Section id="source" title={s.source}>
        <Paragraphs items={m.source} />
        <QueryBoundary query={meta} lines={3}>
          {(d) => (
            <dl data-testid="source-facts">
              <dt>Издател</dt>
              <dd>{d.source.publisher ?? "–"}</dd>
              <dt>Набор</dt>
              <dd>
                {d.source.dataset_url ? (
                  <Anchor href={d.source.dataset_url} target="_blank" rel="noopener noreferrer">
                    {d.source.dataset_name} ↗
                  </Anchor>
                ) : (
                  d.source.dataset_name
                )}
              </dd>
              <dt>Лиценз</dt>
              <dd>
                {d.source.license_url ? (
                  <Anchor href={d.source.license_url} target="_blank" rel="noopener noreferrer">
                    {d.source.license} ↗
                  </Anchor>
                ) : (
                  d.source.license
                )}
              </dd>
              <dt>Разглеждана ревизия</dt>
              <dd>
                {d.dataset_revision} · публикувана на {fmtDateTime(d.revision.published_at as string)} · последна версия
                на регистъра: {fmtLabel(d.revision.latest_snapshot_label as string)}
                {d.revision.data_mode === "fixture" && <span className="sa-flag">⚠ синтетични данни</span>}
              </dd>
              <dt>Версии на правилата</dt>
              <dd>
                {Object.entries(d.rules)
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(" · ")}
              </dd>
            </dl>
          )}
        </QueryBoundary>
      </Section>

      <Section id="unofficial" title={s.unofficial}>
        <Paragraphs items={m.unofficial} />
      </Section>

      <Section id="coverage" title={s.coverage}>
        <Paragraphs items={m.coverage} />
        <QueryBoundary query={snaps} lines={6}>
          {(d) => {
            const x = d.data;
            const years = [...new Set(x.calendar.map((c) => c.month.slice(0, 4)))];
            const byMonth = new Map(x.calendar.map((c) => [c.month, c]));
            return (
              <Stack gap="md">
                <div>
                  <h3 style={{ fontSize: 17 }}>Календар на версиите</h3>
                  <Text size="sm" className="sa-secondary">
                    ● основен регистър · ○ списък на заличените · – няма версия за месеца. Основни версии:{" "}
                    {fmtInt(x.active.length)}; списъци на заличените: {fmtInt(x.deleted.length)}.
                  </Text>
                  <div
                    className="sa-table-scroll"
                    tabIndex={0}
                    role="region"
                    aria-label="Календар на версиите"
                    style={{ marginTop: 6 }}
                  >
                    <table data-testid="coverage-calendar">
                      <thead>
                        <tr>
                          <th scope="col">Година</th>
                          {Array.from({ length: 12 }, (_, i) => (
                            <th key={i} scope="col" className="num">
                              {String(i + 1).padStart(2, "0")}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {years.map((y) => (
                          <tr key={y}>
                            <th scope="row">{y}</th>
                            {Array.from({ length: 12 }, (_, i) => {
                              const c = byMonth.get(`${y}-${String(i + 1).padStart(2, "0")}`);
                              const text = !c
                                ? ""
                                : c.has_active && c.has_deleted
                                  ? "● ○"
                                  : c.has_active
                                    ? "●"
                                    : c.has_deleted
                                      ? "○"
                                      : "–";
                              const label = !c
                                ? "извън периода"
                                : c.has_active
                                  ? "има версия на основния регистър"
                                  : "няма версия на основния регистър";
                              return (
                                <td
                                  key={i}
                                  className="num"
                                  aria-label={`${String(i + 1).padStart(2, "0")}.${y}: ${label}${c?.has_deleted ? ", има списък на заличените" : ""}`}
                                  style={c && !c.has_active ? { background: "var(--sa-page)" } : undefined}
                                >
                                  {text}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
                {x.gap_intervals.length > 0 && (
                  <div data-testid="gap-list">
                    <h3 style={{ fontSize: 17 }}>
                      Интервали без версии (над {x.gap_break_days} дни между съседни версии)
                    </h3>
                    <ul>
                      {x.gap_intervals.map((g) => (
                        <li key={g.from_label}>
                          {fmtLabel(g.from_label)} → {fmtLabel(g.to_label)}: {fmtInt(g.days)} дни
                        </li>
                      ))}
                    </ul>
                    <Text size="sm" className="sa-secondary">
                      Месеци без версия на основния регистър: {fmtInt(x.missing_months.length)}.
                    </Text>
                  </div>
                )}
                <div>
                  <ExportMenu
                    spec={{ filename: "sportatlas_snapshots", csvUrl: apiUrl("/export/snapshots.csv", { revision }) }}
                  />
                  <DataTable
                    testId="versions-table"
                    caption="Версии на основния регистър"
                    rows={[...x.active].reverse()}
                    rowKey={(r) => r.label}
                    maxHeight={380}
                    columns={[
                      { key: "label", header: t.common.version, render: (r) => versionText(r) },
                      {
                        key: "rows",
                        header: t.metric.registrations,
                        numeric: true,
                        render: (r) => fmtInt(r.row_count),
                      },
                      {
                        key: "published",
                        header: "Публикувана в портала",
                        render: (r) => fmtDate(r.source_published_at),
                      },
                      {
                        key: "flags",
                        header: "Бележки",
                        render: (r) =>
                          [
                            r.duplicate_of_label ? `еднаква с версия ${fmtLabel(r.duplicate_of_label)}` : "",
                            r.published_retrospectively ? "публикувана със задна дата" : "",
                          ]
                            .filter(Boolean)
                            .join("; ") || "–",
                      },
                    ]}
                  />
                </div>
                <DataTable
                  caption="Списъци на заличените"
                  rows={[...x.deleted].reverse()}
                  rowKey={(r) => r.label}
                  maxHeight={260}
                  columns={[
                    { key: "label", header: "Списък", render: (r) => versionText(r) },
                    { key: "rows", header: "Редове в списъка", numeric: true, render: (r) => fmtInt(r.row_count) },
                    { key: "published", header: "Публикуван в портала", render: (r) => fmtDate(r.source_published_at) },
                  ]}
                />
                <div data-testid="excluded-resources">
                  <h3 style={{ fontSize: 17 }}>Ресурси, които не са използвани</h3>
                  {x.excluded_resources.length === 0 ? (
                    <Text size="sm">Всички ресурси от портала са приети.</Text>
                  ) : (
                    <DataTable
                      caption="Ресурси в карантина, изключени или неизтеглени"
                      rows={x.excluded_resources}
                      rowKey={(r) => r.resource_id}
                      columns={[
                        { key: "id", header: "Ресурс", render: (r) => r.resource_id },
                        { key: "title", header: "Заглавие в портала", render: (r) => r.title },
                        { key: "kind", header: "Вид по заглавие", render: (r) => KIND[r.kind] ?? r.kind },
                        {
                          key: "status",
                          header: t.common.status,
                          render: (r) => VALIDATION[r.validation_status] ?? r.validation_status,
                        },
                        {
                          key: "reason",
                          header: "Причина",
                          render: (r) => REASON[r.reason_code ?? ""] ?? r.reason_code ?? "–",
                        },
                      ]}
                    />
                  )}
                </div>
              </Stack>
            );
          }}
        </QueryBoundary>
      </Section>

      <Section id="glossary" title={s.glossary}>
        <dl>
          {m.glossary.map(([term, text]) => (
            <div key={term}>
              <dt style={{ fontWeight: 600, marginTop: 10 }}>{term}</dt>
              <dd style={{ margin: 0, maxWidth: "78ch", lineHeight: 1.55 }}>{text}</dd>
            </div>
          ))}
        </dl>
      </Section>

      <Section id="normalization" title={s.normalization}>
        <Paragraphs items={m.normalization} />
      </Section>

      <Section id="geography" title={s.geography}>
        <Paragraphs items={m.geography} />
        <QueryBoundary query={meta} lines={3}>
          {(d) => {
            const geo = (d.reference.geo_sources ?? []) as Record<string, string | number | null>[];
            return (
              <DataTable
                testId="geo-sources"
                caption="Използвани географски ресурси на НСИ"
                rows={geo}
                rowKey={(r) => String(r.level)}
                columns={[
                  {
                    key: "level",
                    header: t.level.label,
                    render: (r) => (r.level === "district" ? t.level.district : t.level.municipality),
                  },
                  { key: "file", header: "Файл и слой", render: (r) => `${r.file} · ${r.layer}` },
                  {
                    key: "ref",
                    header: "Референтна дата",
                    render: (r) => `${fmtDate(String(r.reference_date))} (версия ${r.boundaries_version})`,
                  },
                  { key: "n", header: "Обекти", numeric: true, render: (r) => fmtInt(Number(r.feature_count)) },
                  { key: "crs", header: "Координатна система", render: (r) => `${r.source_crs} → ${r.target_crs}` },
                  { key: "tol", header: "Опростяване", render: (r) => `${r.tolerance_m} m` },
                  {
                    key: "retrieved",
                    header: "Изтеглен на",
                    render: (r) => fmtDate(r.retrieved_at ? String(r.retrieved_at) : null),
                  },
                ]}
              />
            );
          }}
        </QueryBoundary>
      </Section>

      <Section id="limits" title={s.limits}>
        <ul>
          {m.limits.map((p) => (
            <li key={p.slice(0, 40)}>{p}</li>
          ))}
        </ul>
      </Section>

      <Section id="status" title={s.status}>
        <QueryBoundary query={status} lines={4}>
          {(d) => {
            const st = STATUS_TEXT[d.status] ?? STATUS_TEXT.error;
            return (
              <Stack gap="sm" data-testid="sync-status">
                <dl>
                  <dt>Състояние</dt>
                  <dd className={st.cls} data-testid="status-overall" data-status={d.status}>
                    {st.symbol} {st.text}
                  </dd>
                  <dt>Последна проверка на източника</dt>
                  <dd data-testid="status-last-checked">{fmtDateTime(d.last_checked_at)}</dd>
                  <dt>Последно успешно публикуване</dt>
                  <dd data-testid="status-last-publish">{fmtDateTime(d.last_successful_publish_at)}</dd>
                  <dt>Последна дата на данните</dt>
                  <dd data-testid="status-latest">{fmtLabel(d.latest_snapshot_label)}</dd>
                  <dt>Автоматична ежедневна проверка</dt>
                  <dd
                    className={d.scheduler === "enabled" ? "sa-status-ok" : "sa-status-off"}
                    data-testid="status-scheduler"
                  >
                    {d.scheduler === "enabled" ? "✓ включена" : "⦸ изключена – проверките се пускат ръчно"}
                  </dd>
                  <dt>Ресурси</dt>
                  <dd data-testid="status-resources">
                    {Object.entries(d.resource_counts)
                      .map(([k, n]) => `${VALIDATION[k] ?? k}: ${fmtInt(n)}`)
                      .join(" · ") || "–"}
                  </dd>
                </dl>
                <Text size="sm" className="sa-secondary">
                  Проверката на източника и публикуването са различни моменти: проверка без нови данни не променя датата
                  на последното публикуване. Обновяването се управлява само от командния ред; през приложението не могат
                  да се правят промени.
                </Text>
                {d.problem_resources.length > 0 && (
                  <DataTable
                    caption="Ресурси с особено състояние"
                    rows={d.problem_resources}
                    rowKey={(r) => r.resource_id}
                    columns={[
                      { key: "id", header: "Ресурс", render: (r) => r.resource_id },
                      {
                        key: "status",
                        header: t.common.status,
                        render: (r) => VALIDATION[r.validation_status ?? ""] ?? r.validation_status,
                      },
                      {
                        key: "reason",
                        header: "Причина",
                        render: (r) => REASON[r.reason_code ?? ""] ?? r.reason_code ?? "–",
                      },
                    ]}
                  />
                )}
                <DataTable
                  testId="runs-table"
                  caption="Последни изпълнения"
                  rows={d.runs}
                  rowKey={(r) => String(r.run_id)}
                  maxHeight={300}
                  columns={[
                    { key: "started", header: "Начало", render: (r) => fmtDateTime(r.started_at) },
                    {
                      key: "kind",
                      header: "Вид",
                      render: (r) => (r.kind === "bootstrap" ? "първоначално зареждане" : `синхронизация (${r.mode})`),
                    },
                    { key: "status", header: "Резултат", render: (r) => RUN_STATUS[r.status] ?? r.status },
                    {
                      key: "reasons",
                      header: "Кодове на причини",
                      render: (r) => r.reason_codes.map((c) => REASON[c] ?? c).join("; ") || "–",
                    },
                    { key: "rev", header: t.footer.revision, render: (r) => r.revision_id ?? "–" },
                  ]}
                />
              </Stack>
            );
          }}
        </QueryBoundary>
      </Section>

      <Section id="privacy" title={s.privacy}>
        <Paragraphs items={m.privacy} />
      </Section>

      <Section id="contact" title={s.contact}>
        <QueryBoundary query={meta} lines={2}>
          {(d) => (
            <dl>
              <dt>Оператор и контакт</dt>
              <dd data-testid="operator-contact">{d.operator_contact ?? "предстои да бъде определен"}</dd>
              <dt>Код</dt>
              <dd>
                Собственият код на приложението е с лиценз MIT. Данните и географските файлове остават под условията на
                своите източници.
              </dd>
              <dt>Версия на приложението</dt>
              <dd>
                {d.app_version} · методология {String(d.methodology.version)}
              </dd>
            </dl>
          )}
        </QueryBoundary>
      </Section>

      <Section id="api" title={s.api}>
        <Paragraphs items={m.api} />
        <p>
          <Anchor href="/api/docs" target="_blank" rel="noopener noreferrer">
            Описание на програмния интерфейс (OpenAPI) ↗
          </Anchor>
        </p>
      </Section>
    </Stack>
  );
}
