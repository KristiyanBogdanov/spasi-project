/** Details of the selected region within the current filters (FR-A06). */
import { Anchor, Button, Group, SimpleGrid, Stack, Text } from "@mantine/core";
import { Link } from "react-router-dom";
import type { Params } from "../../api/client";
import { useRegionProfile } from "../../api/queries";
import type { GapInterval, Level } from "../../api/types";
import { useApp } from "../../app/AppContext";
import { t } from "../../i18n/bg";
import { fmtInt, fmtPct } from "../../lib/format";
import { carry } from "../../state/urlState";
import { HistoryLineChart } from "../charts/Charts";
import { QueryBoundary } from "../states/States";

interface Props {
  level: Level;
  code: string;
  params: Params;
  keep: Record<string, unknown>;
  onDrill?: () => void;
  /** Intervals without versions (from the API), so the small line is broken exactly like the big ones. */
  gaps: GapInterval[];
}

export function RegionPanel({ level, code, params, keep, onDrill, gaps }: Props) {
  const { catalog } = useApp();
  const profile = useRegionProfile(level, code, params);
  const filters = carry(keep, ["snapshot", "revision", "sport", "federation"]);
  const and = (extra: string) => (filters ? `${filters}&${extra}` : `?${extra}`);
  return (
    <section className="sa-surface" style={{ padding: 16 }} aria-label={t.atlas.panel.title} data-testid="region-panel">
      <QueryBoundary query={profile} lines={5}>
        {(d) => {
          const p = d.data;
          const top = p.top_sports[0];
          return (
            <Stack gap="sm">
              <div>
                <h2 style={{ margin: 0, fontSize: 18 }} data-testid="region-panel-name">
                  {p.name}
                </h2>
                {p.parent && (
                  <Text size="sm" className="sa-secondary">
                    {t.atlas.panel.parent}: {p.parent.name}
                  </Text>
                )}
              </div>
              <SimpleGrid cols={3} spacing="xs">
                <Stat
                  label={t.metric.registrations}
                  value={fmtInt(p.kpis.registrations)}
                  testId="panel-registrations"
                />
                <Stat label={t.metric.entities} value={fmtInt(p.kpis.entities)} testId="panel-entities" />
                <Stat label={t.metric.diversity} value={fmtInt(p.kpis.diversity)} testId="panel-diversity" />
              </SimpleGrid>
              <div>
                <Text fw={600} size="sm">
                  {t.atlas.panel.topSports}
                </Text>
                {p.top_sports.length === 0 ? (
                  <Text size="sm" className="sa-secondary">
                    {t.atlas.panel.noSports}
                  </Text>
                ) : (
                  <>
                    {top && (
                      <Text size="sm" className="sa-secondary">
                        {t.atlas.panel.topShare(top.name, fmtPct(top.share))}
                      </Text>
                    )}
                    <ol style={{ margin: "4px 0 0", paddingLeft: 20, fontSize: 14 }}>
                      {p.top_sports.slice(0, 5).map((s) => (
                        <li key={s.id}>
                          <Anchor
                            component={Link}
                            to={`/sports/${s.id}${carry(keep, ["snapshot", "revision"])}`}
                            size="sm"
                          >
                            {s.name}
                          </Anchor>{" "}
                          – {fmtInt(s.registrations)} ({fmtPct(s.share)})
                        </li>
                      ))}
                    </ol>
                  </>
                )}
              </div>
              <div>
                <Text fw={600} size="sm">
                  {t.atlas.panel.history}
                </Text>
                <HistoryLineChart
                  compact
                  height={150}
                  series={[
                    {
                      id: code,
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
                  gapIntervals={gaps}
                  selectedLabel={d.snapshot?.label}
                  unitShort={t.metric.registrations}
                  ariaLabel={`${t.atlas.panel.history}: ${p.name}`}
                />
              </div>
              <Group gap="xs">
                <Button
                  component={Link}
                  to={`/history${and(`dim=region&level=${level}&series=${code}`)}`}
                  size="xs"
                  variant="outline"
                >
                  {t.atlas.panel.toHistory}
                </Button>
                <Button
                  component={Link}
                  to={`/compare${and(`kind=${level}&ids=${code}`)}`}
                  size="xs"
                  variant="outline"
                  data-testid="panel-add-compare"
                >
                  {t.atlas.panel.addCompare}
                </Button>
                {level === "district" && onDrill && (
                  <Button size="xs" onClick={onDrill} data-testid="panel-drill">
                    {t.atlas.drill}
                  </Button>
                )}
                {catalog ? (
                  <Button component={Link} to={`/clubs${and(`${level}=${code}`)}`} size="xs" variant="outline">
                    {t.atlas.panel.clubs}
                  </Button>
                ) : (
                  d.source.dataset_url && (
                    <Anchor href={d.source.dataset_url} target="_blank" rel="noopener noreferrer" size="sm">
                      {t.atlas.panel.official} ↗
                    </Anchor>
                  )
                )}
              </Group>
            </Stack>
          );
        }}
      </QueryBoundary>
    </section>
  );
}

function Stat({ label, value, testId }: { label: string; value: string; testId: string }) {
  return (
    <div>
      <Text size="xs" className="sa-secondary">
        {label}
      </Text>
      <Text fw={600} fz={20} data-testid={testId}>
        {value}
      </Text>
    </div>
  );
}
