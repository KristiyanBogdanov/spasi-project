/** Application shell: skip link, header navigation, banners, main region and footer. */
import { Anchor, Burger, Button, Collapse, Container, Group, Stack, Text } from "@mantine/core";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useSearchParams } from "react-router-dom";
import { useMetadata } from "../api/queries";
import { HatchDefs } from "../components/map/ChoroplethMap";
import { InvalidParams, sourceText } from "../components/common/Common";
import { Loading } from "../components/states/States";
import { Notice } from "../components/common/Notice";
import { t } from "../i18n/bg";
import { focusMain } from "../lib/a11y";
import { fmtDateTime, fmtLabel } from "../lib/format";
import { carry } from "../state/urlState";
import { AppProvider, useApp } from "./AppContext";

const NAV: { to: string; label: string; catalogOnly?: boolean; match?: string[] }[] = [
  { to: "/", label: t.nav.overview },
  { to: "/atlas", label: t.nav.atlas },
  { to: "/history", label: t.nav.history },
  { to: "/compare", label: t.nav.compare },
  { to: "/sports", label: t.nav.sports, match: ["/sports", "/federations"] },
  { to: "/clubs", label: t.nav.clubs, catalogOnly: true },
  { to: "/methodology", label: t.nav.methodology },
];

function Navigation({ onNavigate, vertical }: { onNavigate?: () => void; vertical?: boolean }) {
  const { catalog } = useApp();
  const [sp] = useSearchParams();
  const location = useLocation();
  // compatible filters travel between pages: the revision and the version
  const keep = carry({ revision: sp.get("revision") ?? "", snapshot: sp.get("snapshot") ?? "" }, [
    "revision",
    "snapshot",
  ]);
  const Wrap = vertical ? Stack : Group;
  return (
    <nav aria-label={t.app.menu}>
      <Wrap gap={vertical ? 2 : 4} wrap={vertical ? undefined : "nowrap"}>
        {NAV.filter((n) => !n.catalogOnly || catalog).map((n) => {
          const active = n.match
            ? n.match.some((m) => location.pathname.startsWith(m))
            : n.to === "/"
              ? location.pathname === "/"
              : location.pathname.startsWith(n.to);
          return (
            <NavLink
              key={n.to}
              to={`${n.to}${keep}`}
              className="sa-nav-link"
              aria-current={active ? "page" : undefined}
              onClick={onNavigate}
              end={n.to === "/"}
            >
              {n.label}
            </NavLink>
          );
        })}
      </Wrap>
    </nav>
  );
}

function Banners() {
  const { caps, revision, revisionInvalid, fixture } = useApp();
  const [sp, setSp] = useSearchParams();
  const meta = useMetadata(revision);
  const toCurrent = () => {
    const next = new URLSearchParams(sp);
    next.delete("revision");
    next.delete("snapshot");
    next.delete("a");
    next.delete("b");
    setSp(next, { replace: false });
  };
  const older = revision && caps?.current_revision && revision !== caps.current_revision && meta.data;
  return (
    <Stack gap="xs">
      {fixture && <Notice color="orange" data-testid="fixture-banner" title={`⚠ ${t.banners.fixture}`} />}
      {revisionInvalid && <InvalidParams names={["revision"]} />}
      {older && (
        <Notice
          color="atlas"

          data-testid="revision-banner"
          title={`ⓘ ${t.banners.oldRevision(fmtDateTime(meta.data?.revision.published_at as string | undefined))}`}
        >
          <Button size="xs" variant="outline" onClick={toCurrent} data-testid="to-current-revision">
            {t.banners.toCurrent}
          </Button>
        </Notice>
      )}
    </Stack>
  );
}

/** A link to a withdrawn or unknown revision gets a clear explanation - never a silent redirect. */
function RevisionGate() {
  const { revision } = useApp();
  const [sp, setSp] = useSearchParams();
  const meta = useMetadata(revision);
  const code = revision && meta.error ? meta.error.code : null;
  if (revision && meta.isLoading) return <Loading />;
  if (code === "revision_withdrawn" || code === "unknown_revision") {
    const gone = code === "revision_withdrawn";
    return (
      <Notice
        color="orange"

        title={`⚠ ${gone ? t.banners.revisionGoneTitle : t.banners.revisionUnknownTitle}`}
        data-testid="revision-gone"
        role="alert"
      >
        <Stack gap="sm" align="flex-start">
          <h1 id="main-content" tabIndex={-1} style={{ fontSize: 16, margin: 0, fontWeight: 400 }}>
            {gone ? t.banners.revisionGoneText : t.banners.revisionUnknownText}
          </h1>
          <Button
            size="sm"
            onClick={() => {
              const next = new URLSearchParams(sp);
              next.delete("revision");
              next.delete("snapshot");
              next.delete("a");
              next.delete("b");
              setSp(next);
            }}
            data-testid="to-current-revision"
          >
            {t.banners.toCurrent}
          </Button>
        </Stack>
      </Notice>
    );
  }
  return <Outlet />;
}

function Footer() {
  const { caps, revision, fixture } = useApp();
  const [sp] = useSearchParams();
  const meta = useMetadata(caps?.current_revision ? revision : null);
  const source = meta.data?.source;
  const label =
    sp.get("snapshot") ??
    (revision ? (meta.data?.revision.latest_snapshot_label as string | undefined) : caps?.latest_snapshot_label);
  return (
    <footer style={{ borderTop: "1px solid var(--sa-border)", background: "var(--sa-surface)", marginTop: 32 }}>
      <Container size="xl" py="md">
        <Stack gap={4}>
          <Text size="sm" fw={600}>
            {t.app.unofficial}
          </Text>
          {source && (
            <Text size="sm" className="sa-secondary">
              {t.footer.source}: {sourceText(source)}
              {source.dataset_url && (
                <>
                  {" · "}
                  <Anchor href={source.dataset_url} target="_blank" rel="noopener noreferrer" size="sm">
                    {t.footer.dataset}
                  </Anchor>
                </>
              )}
            </Text>
          )}
          {!fixture && (
            <Text size="sm" className="sa-secondary">
              {t.footer.boundaries}
            </Text>
          )}
          <Text size="sm" className="sa-secondary" data-testid="footer-version">
            {t.footer.version}: {fmtLabel(label)} · {t.footer.revision}: {revision ?? caps?.current_revision ?? "–"} ·{" "}
            <Anchor component={Link} to="/methodology" size="sm">
              {t.footer.methodology}
            </Anchor>
          </Text>
        </Stack>
      </Container>
    </footer>
  );
}

function Shell() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const first = useRef(true);
  useEffect(() => {
    setOpen(false);
    // after a navigation inside the app the focus moves to the new page heading; on the first load the
    // natural order is kept, so the first Tab reaches the skip link
    if (!first.current && !location.hash) focusMain();
    first.current = false;
  }, [location.pathname, location.hash]);
  return (
    <div style={{ minHeight: "100vh", display: "flex", flexDirection: "column" }}>
      <a href="#main-content" className="skip-link">
        {t.app.skip}
      </a>
      <HatchDefs />
      <header
        style={{
          background: "var(--sa-surface)",
          borderBottom: "1px solid var(--sa-border)",
          position: "sticky",
          top: 0,
          zIndex: 500,
        }}
      >
        <Container size="xl">
          <Group justify="space-between" wrap="nowrap" gap="md">
            <Link
              to="/"
              style={{
                textDecoration: "none",
                color: "var(--sa-text)",
                fontWeight: 700,
                fontSize: 18,
                whiteSpace: "nowrap",
              }}
            >
              {t.app.name}
            </Link>
            <Group visibleFrom="lg" gap={4} wrap="nowrap">
              <Navigation />
            </Group>
            <Burger
              hiddenFrom="lg"
              opened={open}
              onClick={() => setOpen((o) => !o)}
              aria-label={open ? t.app.closeMenu : t.app.openMenu}
              aria-expanded={open}
              size="sm"
            />
          </Group>
          <Collapse expanded={open} hiddenFrom="lg">
            <div style={{ paddingTop: 8 }}>
              <Navigation vertical onNavigate={() => setOpen(false)} />
            </div>
          </Collapse>
        </Container>
      </header>
      <main style={{ flex: 1 }}>
        <Container size="xl" py="md">
          <Stack gap="md">
            <Banners />
            <RevisionGate />
          </Stack>
        </Container>
      </main>
      <Footer />
    </div>
  );
}

export function Layout() {
  return (
    <AppProvider>
      <Shell />
    </AppProvider>
  );
}
