-- SportAtlas BG database (spec §6.2). Only allowlisted registry fields are stored (spec §6.1).
-- Additions to the spec schema are marked "added" and explained in docs/decisions.md.
PRAGMA foreign_keys = ON;

CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE districts     (code TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE municipalities(code TEXT PRIMARY KEY, name TEXT NOT NULL, district_code TEXT NOT NULL REFERENCES districts(code));
CREATE TABLE settlements   (ekatte TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, municipality_code TEXT NOT NULL REFERENCES municipalities(code));

CREATE TABLE versions (
  id INTEGER PRIMARY KEY,
  label TEXT NOT NULL UNIQUE,
  precision TEXT NOT NULL CHECK (precision IN ('day','month')),
  as_of DATE NOT NULL,
  resource_id TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  retrieved_at TEXT NOT NULL,
  legal_entities INTEGER NOT NULL
);

CREATE TABLE sports      (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, short_name TEXT NOT NULL, slug TEXT NOT NULL UNIQUE);
CREATE TABLE federations (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, short_name TEXT NOT NULL, slug TEXT NOT NULL UNIQUE);

CREATE TABLE club_rows (
  version_id INTEGER NOT NULL REFERENCES versions(id),
  row_no INTEGER NOT NULL,
  registration_no TEXT,
  regno_valid INTEGER NOT NULL,
  prefix TEXT,
  club_name TEXT NOT NULL,
  sport_raw TEXT NOT NULL, sport_id INTEGER REFERENCES sports(id),
  federation_raw TEXT NOT NULL, federation_id INTEGER REFERENCES federations(id),
  seat_raw TEXT NOT NULL, municipality_raw TEXT NOT NULL, district_raw TEXT NOT NULL,
  settlement_ekatte TEXT, municipality_code TEXT, district_code TEXT, geo_level TEXT NOT NULL,
  registration_date DATE,
  PRIMARY KEY (version_id, row_no)
);
CREATE INDEX club_rows_muni ON club_rows(version_id, municipality_code);
CREATE INDEX club_rows_dist ON club_rows(version_id, district_code);
CREATE INDEX club_rows_sport ON club_rows(version_id, sport_id);
CREATE INDEX club_rows_reg ON club_rows(registration_no);

-- added: the rows of every deletion list (allowlisted fields; the free-text reason is stored only as its
-- category), so deletion records can be rebuilt exactly when a list is republished.
CREATE TABLE deletion_rows (
  list_label TEXT NOT NULL REFERENCES deletion_lists(label),
  row_no INTEGER NOT NULL,
  registration_no TEXT NOT NULL,
  club_name TEXT NOT NULL,
  stated_deletion_date DATE,
  reason_category TEXT NOT NULL,
  sport_raw TEXT NOT NULL,
  seat_raw TEXT NOT NULL,
  PRIMARY KEY (list_label, row_no)
);

CREATE TABLE deletion_records (
  id INTEGER PRIMARY KEY,
  registration_no TEXT, club_name TEXT NOT NULL,
  deletion_date DATE,
  reason_category TEXT NOT NULL,
  sport_raw TEXT NOT NULL, sport_id INTEGER REFERENCES sports(id),
  seat_raw TEXT NOT NULL, municipality_code TEXT, district_code TEXT,
  first_list_label TEXT NOT NULL, last_list_label TEXT NOT NULL
);

CREATE TABLE deletion_lists (label TEXT PRIMARY KEY, as_of DATE NOT NULL, resource_id TEXT NOT NULL, sha256 TEXT NOT NULL, retrieved_at TEXT NOT NULL, rows INTEGER NOT NULL);

CREATE TABLE version_totals (version_id INTEGER PRIMARY KEY REFERENCES versions(id), clubs INTEGER NOT NULL, sports INTEGER NOT NULL,
  federations INTEGER NOT NULL, municipalities_with_club INTEGER NOT NULL, legal_entities INTEGER NOT NULL, added INTEGER, removed INTEGER);
CREATE TABLE agg_muni (version_id INTEGER, municipality_code TEXT, clubs INTEGER NOT NULL, sports INTEGER NOT NULL, PRIMARY KEY (version_id, municipality_code));
CREATE TABLE agg_district (version_id INTEGER, district_code TEXT, clubs INTEGER NOT NULL, sports INTEGER NOT NULL, municipalities_with_club INTEGER NOT NULL, PRIMARY KEY (version_id, district_code));
CREATE TABLE agg_muni_sport (version_id INTEGER, municipality_code TEXT, sport_id INTEGER, clubs INTEGER NOT NULL, PRIMARY KEY (version_id, municipality_code, sport_id));
CREATE TABLE agg_district_sport (version_id INTEGER, district_code TEXT, sport_id INTEGER, clubs INTEGER NOT NULL, PRIMARY KEY (version_id, district_code, sport_id));
CREATE TABLE agg_national_sport (version_id INTEGER, sport_id INTEGER, clubs INTEGER NOT NULL, municipalities_with_club INTEGER NOT NULL, PRIMARY KEY (version_id, sport_id));
CREATE TABLE agg_federation (version_id INTEGER, federation_id INTEGER, clubs INTEGER NOT NULL, PRIMARY KEY (version_id, federation_id));

-- added columns: remote_updated_at / remote_version / n_rows (the daily check compares portal metadata,
-- spec §7.2) and uri (download address of the resource).
CREATE TABLE sync_state (resource_id TEXT PRIMARY KEY, kind TEXT NOT NULL, label TEXT, sha256 TEXT NOT NULL, retrieved_at TEXT NOT NULL, status TEXT NOT NULL,
  uri TEXT, remote_updated_at TEXT, remote_version TEXT, n_rows INTEGER);
CREATE TABLE sync_runs (id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL,
  checked INTEGER, downloaded INTEGER, accepted INTEGER, quarantined INTEGER, published INTEGER NOT NULL DEFAULT 0, reason_code TEXT, message TEXT);
