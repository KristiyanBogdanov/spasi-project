"""Response models. They document the contract in OpenAPI and are the source of the typed client."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

Status = Literal["observed", "zero", "zero_with_unknown", "unknown", "not_applicable", "no_observation"]
Comparability = Literal["stable", "relabelled", "scope_changed", "unreviewed"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorBody(Model):
    code: str
    message: str
    details: dict[str, Any] | None = None


class Warning(Model):
    code: str
    message: str


class Source(Model):
    publisher: str | None = None
    dataset_name: str | None = None
    dataset_id: str | None = None
    dataset_url: str | None = None
    license: str | None = None
    license_url: str | None = None
    portal: str | None = None


class SnapshotRef(Model):
    label: str
    precision: Literal["day", "month"]
    sort_date: str


class FiltersOut(Model):
    sports: list[str] = []
    federations: list[str] = []
    level: str | None = None
    region: str | None = None


class Envelope(Model):
    dataset_revision: str
    snapshot: SnapshotRef | None = None
    a: SnapshotRef | None = None
    b: SnapshotRef | None = None
    filters: FiltersOut
    metric: str | None = None
    unit: str | None = None
    methodology_version: str
    warnings: list[Warning]
    source: Source


# ---------------- capabilities / status / metadata ----------------
class BootstrapState(Model):
    state: str | None = None
    step: str | None = None
    step_no: int | None = None
    steps_total: int | None = None
    message: str | None = None
    progress: dict[str, Any] | None = None
    completed_at: str | None = None
    updated_at: str | None = None
    error_code: str | None = None
    duration_s: float | None = None


class Capabilities(Model):
    catalog: bool
    scheduler: Literal["enabled", "disabled"]
    data_mode: str | None
    current_revision: str | None
    current_revision_published_at: str | None = None
    latest_snapshot_label: str | None = None
    bootstrap: BootstrapState
    api_version: str
    methodology_version: str


class RunStep(Model):
    step: str
    state: str
    at: str | None = None
    started_at: str | None = None
    counter: int | None = None
    message: str | None = None


class RunOut(Model):
    run_id: int
    kind: str
    mode: str
    status: str
    started_at: str | None
    finished_at: str | None
    counts: dict[str, Any]
    reason_codes: list[str]
    steps: list[RunStep]
    revision_id: str | None


class ResourceProblem(Model):
    resource_id: str
    kind: str | None = None
    validation_status: str | None = None
    reason_code: str | None = None


class StatusOut(Model):
    status: Literal["ok", "degraded", "error", "disabled", "bootstrapping"]
    scheduler: Literal["enabled", "disabled"]
    catalog: Literal["enabled", "disabled"]
    current_revision: str | None
    data_mode: str | None
    degraded: bool
    last_checked_at: str | None
    last_successful_publish_at: str | None
    latest_snapshot_label: str | None
    resource_counts: dict[str, int]
    problem_resources: list[ResourceProblem]
    missing_resources: list[ResourceProblem]
    warnings: list[dict[str, Any]]
    bootstrap: BootstrapState
    runs: list[RunOut]


class MetadataOut(Model):
    dataset_revision: str
    source: Source
    unofficial: bool
    revision: dict[str, Any]
    rules: dict[str, str]
    reference: dict[str, Any]
    counts: dict[str, int]
    methodology: dict[str, Any]
    operator_contact: str | None
    app_version: str
    warnings: list[Warning]


# ---------------- snapshots / dimensions ----------------
class SnapshotRow(SnapshotRef):
    period_start: str
    period_end: str
    source_published_at: str | None
    row_count: int
    duplicate_of_label: str | None
    published_retrospectively: bool | None
    resource_id: str


class CalendarMonth(Model):
    month: str
    has_active: bool
    has_deleted: bool


class GapInterval(Model):
    from_label: str
    to_label: str
    from_sort_date: str
    to_sort_date: str
    days: int


class ExcludedResource(Model):
    resource_id: str
    kind: str
    title: str
    validation_status: str
    reason_code: str | None
    source_created_at: str | None


class SnapshotsData(Model):
    active: list[SnapshotRow]
    deleted: list[SnapshotRow]
    calendar: list[CalendarMonth]
    gap_intervals: list[GapInterval]
    missing_months: list[str]
    excluded_resources: list[ExcludedResource]
    resource_counts: dict[str, int]
    gap_break_days: int


class SnapshotsOut(Envelope):
    data: SnapshotsData


class DistrictOption(Model):
    code: str
    name: str


class MunicipalityOption(Model):
    code: str
    name: str
    district_code: str


class SportOption(Model):
    id: str
    name: str
    canonical_name: str
    comparability: Comparability
    present: bool
    unknown: bool


class FederationOption(Model):
    id: str
    name: str
    canonical_name: str
    sport_id: str
    comparability: Comparability
    present: bool
    same_name_federation_ids: list[str]


class DimensionsData(Model):
    districts: list[DistrictOption]
    municipalities: list[MunicipalityOption]
    sports: list[SportOption]
    federations: list[FederationOption]


class DimensionsOut(Envelope):
    data: DimensionsData


# ---------------- overview / regions ----------------
class Kpis(Model):
    registrations: int
    entities: int
    entities_unknown: int
    diversity: int
    federations: int
    reach_municipalities: int
    reach_districts: int
    unknown_municipality_records: int
    unknown_district_records: int
    unresolved_records: int
    municipalities_total: int | None = None
    municipalities_without: int | None = None
    districts_total: int | None = None


class RankRow(Model):
    id: str
    name: str
    registrations: int
    entities: int
    share: float | None


class Point(Model):
    period: str
    label: str | None
    precision: Literal["day", "month"] | None
    sort_date: str | None
    value: int | None
    status: Status
    flags: list[str]


class Series(Model):
    id: str
    name: str
    points: list[Point]


class InitialFill(Model):
    until_label: str
    interpretation: bool
    applies: bool | None = None


class HistoryData(Model):
    series: list[Series]
    gap_intervals: list[GapInterval]
    missing_months: list[str]
    initial_fill: InitialFill


class OverviewData(Model):
    kpis: Kpis
    top_sports: list[RankRow]
    top_districts: list[RankRow]
    history: HistoryData


class OverviewOut(Envelope):
    data: OverviewData


class RegionRow(Model):
    code: str
    name: str
    parent_code: str | None
    value: int
    status: Status
    share: float | None
    a: int | None = None
    b: int | None = None
    delta: int | None = None
    delta_pct: float | None = None
    delta_pct_status: str | None = None
    status_b: Status | None = None


class UnknownBucket(Model):
    records: int
    value: int
    status: Literal["unknown"]


class RegionTotals(Model):
    value: int
    registrations: int
    units: int
    units_with_value: int
    a: int | None = None
    b: int | None = None
    delta: int | None = None
    delta_pct: float | None = None
    delta_pct_status: str | None = None
    units_with_value_b: int | None = None


class RegionsOut(Envelope):
    level: str
    district: str | None
    data: list[RegionRow]
    unknown_geography_records: int
    unknown: UnknownBucket
    unknown_b: UnknownBucket | None = None
    totals: RegionTotals


class RegionHistoryPoint(SnapshotRef):
    registrations: int
    entities: int
    diversity: int
    reach_municipalities: int
    reach_districts: int


class RegionRef(Model):
    code: str
    name: str


class RegionChild(Model):
    code: str
    name: str
    value: int
    status: Status


class RegionProfileData(Model):
    level: str
    code: str
    name: str
    parent: RegionRef | None
    kpis: Kpis
    top_sports: list[RankRow]
    top_federations: list[RankRow]
    history: list[RegionHistoryPoint]
    municipalities: list[RegionChild] | None
    unknown_geography_records: int


class RegionProfileOut(Envelope):
    data: RegionProfileData


class HistoryOut(Envelope):
    dim: str
    level: str | None
    granularity: str
    range: dict[str, str | None]
    data: HistoryData


# ---------------- transitions / events ----------------
class TransitionData(Model):
    a: SnapshotRef
    b: SnapshotRef
    days_between: int
    gap: bool
    identical_files: bool
    n_a: int
    n_b: int
    net_change: int
    appeared: int
    disappeared: int
    unchanged: int
    changed: int
    moved_in: int
    moved_out: int
    unresolved_a: int
    unresolved_b: int
    changed_by_field: dict[str, int]
    balance_ok: bool


class TransitionOut(Envelope):
    data: TransitionData


class TransitionsConsecutiveOut(Envelope):
    range: dict[str, str | None]
    data: list[TransitionData]


class EventPoint(Model):
    period: str
    value: int
    coverage: str
    flags: list[str]
    of_which_in_latest_snapshot: int | None = None


class Breakdown(Model):
    id: str | None
    records: int
    reliable_date: int
    name: str | None = None


class EventsData(Model):
    points: list[EventPoint]
    totals: dict[str, int]
    first_snapshot_label: str | None = None
    latest_snapshot_label: str | None = None
    initial_fill: InitialFill | None = None
    by_date_quality: list[Breakdown] | None = None
    by_match_status: list[Breakdown] | None = None
    by_reason_category: list[Breakdown] | None = None
    by_sport: list[Breakdown] | None = None
    lists: dict[str, Any] | None = None


class EventsOut(Envelope):
    type: Literal["registrations", "deletions"]
    granularity: Literal["month", "year"]
    data: EventsData


# ---------------- compare ----------------
class CompareValues(Model):
    registrations: int
    entities: int
    diversity: int
    reach_municipalities: int
    reach_districts: int
    entities_unknown: int
    share: float | None


class ChangeOut(Model):
    a: int | None
    b: int | None
    delta: int | None
    delta_pct: float | None
    delta_pct_status: str


class CompareRow(Model):
    id: str | None
    name: str
    kind: str
    role: Literal["target", "context"]
    values: CompareValues
    values_b: CompareValues | None = None
    changes: dict[str, ChangeOut] | None = None


class CompareOut(Envelope):
    kind: str
    ids: list[str]
    context: bool
    denominator: dict[str, int | None]
    data: list[CompareRow]


# ---------------- sports / federations ----------------
class CategoryRow(Model):
    id: str
    name: str
    canonical_name: str
    registrations: int
    entities: int
    share: float | None
    districts: int
    municipalities: int
    comparability: Comparability
    status: Status
    sport_id: str | None = None
    sport_name: str | None = None
    same_name_federation_ids: list[str] | None = None


class CategoryListOut(Envelope):
    denominator: int
    total_items: int
    data: list[CategoryRow]


class NameHistoryRow(Model):
    label: str
    first: SnapshotRef
    last: SnapshotRef
    versions: int


class ProfileKpis(Model):
    registrations: int
    entities: int
    entities_unknown: int
    reach_municipalities: int
    reach_districts: int
    share: float | None
    municipalities_total: int
    districts_total: int


class RelatedFederation(Model):
    id: str
    name: str
    first_snapshot_label: str | None = None
    last_snapshot_label: str | None = None


class SportRef(Model):
    id: str
    name: str
    comparability: Comparability


class CategoryProfileData(Model):
    id: str
    name: str
    canonical_name: str
    present_in_snapshot: bool
    comparability: Comparability
    note: str | None
    label_changed_at: SnapshotRef | None
    first_snapshot_label: str | None
    last_snapshot_label: str | None
    kpis: ProfileKpis
    level: str
    regions: list[RegionRow]
    unknown_geography_records: int
    regions_without: list[RegionRow]
    top_districts: list[RankRow]
    top_municipalities: list[RankRow]
    history: list[RegionHistoryPoint]
    name_history: list[NameHistoryRow]
    prefixes: list[str] | None = None
    federations: list[RankRow] | None = None
    prefix: str | None = None
    sport: SportRef | None = None
    same_name_federations: list[RelatedFederation] | None = None


class CategoryProfileOut(Envelope):
    data: CategoryProfileData


# ---------------- catalogue ----------------
class ClubRow(Model):
    name: str | None
    name_withheld: bool
    name_unavailable: bool
    sport_id: str
    sport: str | None
    federation_id: str
    federation: str | None
    district_code: str | None
    district: str | None
    municipality_code: str | None
    municipality: str | None
    settlement_code: str | None
    settlement_kind: str | None
    settlement: str | None
    registration_date: str | None


class ClubsOut(Envelope):
    data: list[ClubRow]
    total: int
    page: int
    page_size: int
    pages: int
