"""Selection filters: AND between dimensions, OR inside one; an empty set means "all" (SRS 2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..api.errors import ApiError, invalid
from .context import Dimensions

MAX_FILTER_VALUES = 50
LEVELS = ("district", "municipality")
LEVEL_COLUMN = {"district": "district_code", "municipality": "municipality_code"}  # fixed dictionary: never from input


def parse_list(raw: str | None, param: str, limit: int = MAX_FILTER_VALUES) -> tuple[str, ...]:
    """One canonical form: comma separated; the server sorts and de-duplicates."""
    if raw is None or raw.strip() == "":
        return ()
    values = sorted({v.strip() for v in raw.split(",") if v.strip()})
    if len(values) > limit:
        raise ApiError(
            422,
            "too_many_targets",
            f"At most {limit} values are allowed for '{param}'.",
            {"parameter": param, "limit": limit, "received": len(values)},
        )
    for v in values:
        if len(v) > 16:
            raise invalid(param, "Identifier is too long.")
    return tuple(values)


@dataclass(frozen=True)
class Filters:
    sports: tuple[str, ...] = ()
    federations: tuple[str, ...] = ()
    level: str | None = None
    region: str | None = None

    def public(self) -> dict[str, Any]:
        return {"sports": list(self.sports), "federations": list(self.federations), "level": self.level, "region": self.region}

    def where(self, alias: str = "f") -> tuple[str, dict[str, Any]]:
        """SQL fragment (starting with AND) built from fixed pieces; all values are bound parameters."""
        parts: list[str] = []
        params: dict[str, Any] = {}
        if self.sports:
            parts.append(f"AND {alias}.sport_id = ANY(:f_sports)")
            params["f_sports"] = list(self.sports)
        if self.federations:
            parts.append(f"AND {alias}.federation_id = ANY(:f_federations)")
            params["f_federations"] = list(self.federations)
        if self.region is not None and self.level is not None:
            parts.append(f"AND {alias}.{LEVEL_COLUMN[self.level]} = :f_region")
            params["f_region"] = self.region
        return " ".join(parts), params

    def without_region(self) -> Filters:
        return Filters(self.sports, self.federations, None, None)


def check_level(level: str | None, param: str = "level", required: bool = False) -> str | None:
    if level is None or level == "":
        if required:
            raise invalid(param, "A level is required: district or municipality.", allowed=list(LEVELS))
        return None
    if level not in LEVELS:
        raise invalid(param, "Unknown level.", allowed=list(LEVELS))
    return level


def check_region(dims: Dimensions, level: str, code: str, param: str = "region") -> str:
    known = dims.districts if level == "district" else dims.municipalities
    if code not in known:
        raise invalid(param, f"Unknown {level} code.")
    return code


def build_filters(
    dims: Dimensions,
    sport: str | None = None,
    federation: str | None = None,
    level: str | None = None,
    region: str | None = None,
    allow_region: bool = True,
) -> Filters:
    """Validate identifiers BEFORE any SQL: unknown IDs are rejected, never silently dropped."""
    sports = parse_list(sport, "sport")
    federations = parse_list(federation, "federation")
    for s in sports:
        if s not in dims.sports:
            raise invalid("sport", "Unknown sport category identifier.", value=s)
    for f in federations:
        if f not in dims.federations:
            raise invalid("federation", "Unknown federation identifier.", value=f)
    lvl = None
    if region:
        if not allow_region:
            raise invalid("region", "A geographic filter is not available for this report.")
        lvl = check_level(level, required=True)
        assert lvl is not None
        check_region(dims, lvl, region)
        if len(region) > 16:
            raise invalid("region", "Identifier is too long.")
    return Filters(sports, federations, lvl if region else None, region or None)
