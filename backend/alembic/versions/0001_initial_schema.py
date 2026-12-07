"""Initial schema: core (revisions), ops (runs), catalog (conditional) and the read-only API role grants.

Revision ID: 0001
Revises:
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

API_ROLE = "sportatlas_api"

DDL = r"""
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS ops;
CREATE SCHEMA IF NOT EXISTS catalog;

CREATE TABLE core.revision (
    revision_id          text PRIMARY KEY CHECK (revision_id ~ '^r-[0-9a-f]{12}$'),
    created_at           timestamptz NOT NULL,
    published_at         timestamptz,
    input_manifest_hash  text NOT NULL,
    content_hash         text NOT NULL,
    rules                jsonb NOT NULL,
    reference            jsonb NOT NULL,
    manifest             jsonb NOT NULL,
    data_mode            text NOT NULL CHECK (data_mode IN ('portal', 'fixture')),
    status               text NOT NULL CHECK (status IN ('published', 'superseded', 'withdrawn')),
    is_current           boolean NOT NULL DEFAULT false,
    latest_active_label  text,
    degraded             boolean NOT NULL DEFAULT false,
    warnings             jsonb NOT NULL DEFAULT '[]'::jsonb
);
CREATE UNIQUE INDEX revision_one_current ON core.revision (is_current) WHERE is_current;

CREATE TABLE core.source_resource (
    revision_id              text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    resource_id              text NOT NULL,
    kind                     text NOT NULL CHECK (kind IN ('active', 'deleted', 'other', 'unknown')),
    title                    text NOT NULL,
    source_url               text NOT NULL,
    source_created_at        timestamptz,
    source_updated_at        timestamptz,
    retrieved_at             timestamptz,
    sha256                   text NOT NULL,
    size_bytes               bigint,
    content_version          integer NOT NULL,
    is_latest_content        boolean NOT NULL,
    validation_status        text NOT NULL CHECK (validation_status IN
                                 ('accepted', 'quarantined', 'reviewed_exclusion', 'pending', 'missing')),
    reason_code              text,
    duplicate_of_resource_id text,
    license_ref              text,
    PRIMARY KEY (revision_id, resource_id, sha256)
);

CREATE TABLE core.snapshot (
    revision_id          text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    snapshot_id          text NOT NULL,
    kind                 text NOT NULL CHECK (kind IN ('active', 'deleted')),
    label                text NOT NULL,
    precision            text NOT NULL CHECK (precision IN ('day', 'month')),
    sort_date            date NOT NULL,
    period_start         date NOT NULL,
    period_end           date NOT NULL,
    resource_id          text NOT NULL,
    sha256               text NOT NULL,
    duplicate_of         text,
    source_published_at  timestamptz,
    row_count            integer NOT NULL CHECK (row_count >= 0),
    seq                  integer NOT NULL,
    PRIMARY KEY (revision_id, snapshot_id),
    UNIQUE (revision_id, kind, label)
);
CREATE INDEX snapshot_kind_sort ON core.snapshot (revision_id, kind, sort_date);

CREATE TABLE core.district (
    revision_id text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    code        text NOT NULL,
    name        text NOT NULL,
    PRIMARY KEY (revision_id, code)
);

CREATE TABLE core.municipality (
    revision_id   text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    code          text NOT NULL,
    name          text NOT NULL,
    district_code text NOT NULL,
    PRIMARY KEY (revision_id, code),
    FOREIGN KEY (revision_id, district_code) REFERENCES core.district (revision_id, code)
);
CREATE INDEX municipality_district ON core.municipality (revision_id, district_code);

CREATE TABLE core.settlement (
    revision_id       text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    ekatte            text NOT NULL CHECK (ekatte ~ '^[0-9]{5}$'),
    name              text NOT NULL,
    kind              text NOT NULL,
    municipality_code text NOT NULL,
    PRIMARY KEY (revision_id, ekatte),
    FOREIGN KEY (revision_id, municipality_code) REFERENCES core.municipality (revision_id, code)
);

CREATE TABLE core.sport_category (
    revision_id       text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    sport_id          text NOT NULL CHECK (sport_id ~ '^s[0-9]{3}$'),
    canonical_name    text NOT NULL,
    prefixes          text NOT NULL,
    first_snapshot_id text,
    last_snapshot_id  text,
    comparability     text NOT NULL CHECK (comparability IN
                          ('stable', 'relabelled', 'scope_changed', 'unreviewed')),
    note              text,
    PRIMARY KEY (revision_id, sport_id)
);

CREATE TABLE core.sport_snapshot_label (
    revision_id text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    snapshot_id text NOT NULL,
    sport_id    text NOT NULL,
    label       text NOT NULL,
    PRIMARY KEY (revision_id, snapshot_id, sport_id),
    FOREIGN KEY (revision_id, snapshot_id) REFERENCES core.snapshot (revision_id, snapshot_id),
    FOREIGN KEY (revision_id, sport_id) REFERENCES core.sport_category (revision_id, sport_id)
);

CREATE TABLE core.federation (
    revision_id              text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    federation_id            text NOT NULL CHECK (federation_id ~ '^[0-9]{3}$'),
    canonical_name           text NOT NULL,
    sport_id                 text NOT NULL,
    first_snapshot_id        text,
    last_snapshot_id         text,
    same_name_federation_ids text,
    comparability            text NOT NULL CHECK (comparability IN
                                 ('stable', 'relabelled', 'scope_changed', 'unreviewed')),
    note                     text,
    PRIMARY KEY (revision_id, federation_id),
    FOREIGN KEY (revision_id, sport_id) REFERENCES core.sport_category (revision_id, sport_id)
);

CREATE TABLE core.federation_snapshot_label (
    revision_id   text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    snapshot_id   text NOT NULL,
    federation_id text NOT NULL,
    label         text NOT NULL,
    PRIMARY KEY (revision_id, snapshot_id, federation_id),
    FOREIGN KEY (revision_id, snapshot_id) REFERENCES core.snapshot (revision_id, snapshot_id),
    FOREIGN KEY (revision_id, federation_id) REFERENCES core.federation (revision_id, federation_id)
);

CREATE TABLE core.registration_event (
    revision_id       text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    reg_key           integer NOT NULL,
    registration_date date,
    sport_id          text NOT NULL,
    federation_id     text NOT NULL,
    municipality_code text,
    district_code     text,
    first_snapshot_id text NOT NULL,
    last_snapshot_id  text NOT NULL,
    n_snapshots       integer NOT NULL CHECK (n_snapshots >= 1),
    PRIMARY KEY (revision_id, reg_key),
    FOREIGN KEY (revision_id, sport_id) REFERENCES core.sport_category (revision_id, sport_id),
    FOREIGN KEY (revision_id, federation_id) REFERENCES core.federation (revision_id, federation_id),
    FOREIGN KEY (revision_id, municipality_code) REFERENCES core.municipality (revision_id, code),
    FOREIGN KEY (revision_id, district_code) REFERENCES core.district (revision_id, code),
    FOREIGN KEY (revision_id, first_snapshot_id) REFERENCES core.snapshot (revision_id, snapshot_id),
    FOREIGN KEY (revision_id, last_snapshot_id) REFERENCES core.snapshot (revision_id, snapshot_id)
);
CREATE INDEX registration_event_date ON core.registration_event (revision_id, registration_date);

CREATE TABLE core.registration_fact (
    revision_id       text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    snapshot_id       text NOT NULL,
    row_no            integer NOT NULL,
    reg_key           integer,
    entity_key        integer,
    entity_rule       text NOT NULL CHECK (entity_rule IN
                          ('stated_valid', 'zero_padded', 'registration_history', 'unknown')),
    sport_id          text NOT NULL,
    federation_id     text NOT NULL,
    settlement_code   text,
    municipality_code text,
    district_code     text,
    geo_level         text NOT NULL CHECK (geo_level IN ('settlement', 'municipality', 'district', 'unknown')),
    registration_date date,
    benefit           text NOT NULL CHECK (benefit IN ('public', 'private', 'tz', 'unknown')),
    name_rev          integer,
    PRIMARY KEY (revision_id, snapshot_id, row_no),
    CHECK ((entity_key IS NULL) = (entity_rule = 'unknown')),
    FOREIGN KEY (revision_id, snapshot_id) REFERENCES core.snapshot (revision_id, snapshot_id),
    FOREIGN KEY (revision_id, sport_id) REFERENCES core.sport_category (revision_id, sport_id),
    FOREIGN KEY (revision_id, federation_id) REFERENCES core.federation (revision_id, federation_id),
    FOREIGN KEY (revision_id, settlement_code) REFERENCES core.settlement (revision_id, ekatte),
    FOREIGN KEY (revision_id, municipality_code) REFERENCES core.municipality (revision_id, code),
    FOREIGN KEY (revision_id, district_code) REFERENCES core.district (revision_id, code),
    FOREIGN KEY (revision_id, reg_key) REFERENCES core.registration_event (revision_id, reg_key)
);
CREATE UNIQUE INDEX registration_fact_reg_key ON core.registration_fact (revision_id, snapshot_id, reg_key)
    WHERE reg_key IS NOT NULL;
CREATE INDEX registration_fact_municipality ON core.registration_fact (revision_id, snapshot_id, municipality_code);
CREATE INDEX registration_fact_district ON core.registration_fact (revision_id, snapshot_id, district_code);
CREATE INDEX registration_fact_sport ON core.registration_fact (revision_id, snapshot_id, sport_id);
CREATE INDEX registration_fact_federation ON core.registration_fact (revision_id, snapshot_id, federation_id);
CREATE INDEX registration_fact_key ON core.registration_fact (revision_id, reg_key);

CREATE TABLE core.deletion_event (
    revision_id       text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    event_key         integer NOT NULL,
    reg_key           integer,
    match_status      text NOT NULL CHECK (match_status IN ('confirmed', 'probable', 'ambiguous', 'unmatched')),
    federation_id     text,
    sport_id          text NOT NULL,
    deletion_date     date,
    date_quality      text NOT NULL CHECK (date_quality IN
                          ('ok', 'equals_registration_date', 'sequential_autofill_suspect', 'missing')),
    reason_category   text NOT NULL,
    placeholder_regno boolean NOT NULL,
    in_latest_list    boolean NOT NULL,
    first_snapshot_id text NOT NULL,
    last_snapshot_id  text NOT NULL,
    n_lists           integer NOT NULL CHECK (n_lists >= 1),
    PRIMARY KEY (revision_id, event_key),
    CHECK (reg_key IS NULL OR match_status IN ('confirmed', 'probable')),
    FOREIGN KEY (revision_id, reg_key) REFERENCES core.registration_event (revision_id, reg_key),
    FOREIGN KEY (revision_id, sport_id) REFERENCES core.sport_category (revision_id, sport_id),
    FOREIGN KEY (revision_id, federation_id) REFERENCES core.federation (revision_id, federation_id),
    FOREIGN KEY (revision_id, first_snapshot_id) REFERENCES core.snapshot (revision_id, snapshot_id),
    FOREIGN KEY (revision_id, last_snapshot_id) REFERENCES core.snapshot (revision_id, snapshot_id)
);

CREATE TABLE core.deletion_observation (
    revision_id text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    snapshot_id text NOT NULL,
    event_key   integer NOT NULL,
    PRIMARY KEY (revision_id, snapshot_id, event_key),
    FOREIGN KEY (revision_id, snapshot_id) REFERENCES core.snapshot (revision_id, snapshot_id),
    FOREIGN KEY (revision_id, event_key) REFERENCES core.deletion_event (revision_id, event_key)
);

CREATE TABLE core.geo_asset (
    revision_id   text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    level         text NOT NULL CHECK (level IN ('district', 'municipality')),
    geojson       text NOT NULL,
    sha256        text NOT NULL,
    feature_count integer NOT NULL,
    meta          jsonb NOT NULL,
    PRIMARY KEY (revision_id, level)
);

CREATE TABLE ops.sync_run (
    run_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind         text NOT NULL CHECK (kind IN ('bootstrap', 'sync')),
    mode         text NOT NULL,
    started_at   timestamptz NOT NULL,
    finished_at  timestamptz,
    status       text NOT NULL CHECK (status IN ('running', 'ok', 'no_change', 'degraded', 'error', 'skipped')),
    counts       jsonb NOT NULL DEFAULT '{}'::jsonb,
    reason_codes text[] NOT NULL DEFAULT '{}',
    steps        jsonb NOT NULL DEFAULT '[]'::jsonb,
    revision_id  text
);
CREATE INDEX sync_run_started ON ops.sync_run (started_at DESC);

CREATE TABLE ops.app_state (
    key        text PRIMARY KEY,
    value      jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE catalog.club_name (
    revision_id  text NOT NULL REFERENCES core.revision ON DELETE CASCADE,
    reg_key      integer NOT NULL,
    name_rev     integer NOT NULL,
    display_name text NOT NULL,
    withheld     boolean NOT NULL DEFAULT false,
    PRIMARY KEY (revision_id, reg_key, name_rev)
);
"""

GRANTS = f"""
REVOKE ALL ON SCHEMA core, ops, catalog FROM PUBLIC;
GRANT USAGE ON SCHEMA core, ops, catalog TO {API_ROLE};
GRANT SELECT ON ALL TABLES IN SCHEMA core, ops, catalog TO {API_ROLE};
ALTER DEFAULT PRIVILEGES IN SCHEMA core GRANT SELECT ON TABLES TO {API_ROLE};
ALTER DEFAULT PRIVILEGES IN SCHEMA ops GRANT SELECT ON TABLES TO {API_ROLE};
ALTER DEFAULT PRIVILEGES IN SCHEMA catalog GRANT SELECT ON TABLES TO {API_ROLE};
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
DO $$ BEGIN EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database()); END $$;
"""


def upgrade() -> None:
    op.execute(DDL)
    op.execute(GRANTS)


def downgrade() -> None:
    raise NotImplementedError("migrations are forward-only")
