"""Conditional catalogue (L-02): organisation names live only in the private zone and in catalog.club_name."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, text

from .publish import current_revision
from .runtime import EtlError, say


def clear_catalog(engine: Engine, log_tag: str = "catalog") -> int:
    with engine.begin() as conn:
        n = conn.execute(text("DELETE FROM catalog.club_name")).rowcount
    say(log_tag, f"catalogue is disabled; table cleared ({n} rows removed)")
    return int(n or 0)


def load_catalog(engine: Engine, names_path: Path, log_tag: str = "catalog") -> int:
    """Load the names for the CURRENT revision only; a file built for another revision is refused."""
    import pandas as pd

    if not names_path.exists():
        raise EtlError("catalog_names_missing", "the private names table is missing", "run `sportatlas-etl bundle build` first")
    names = pd.read_parquet(names_path)
    with engine.begin() as conn:
        cur = current_revision(conn)
        if cur is None:
            raise EtlError("no_published_data", "there is no current revision")
        revisions = set(names["revision_id"].unique())
        if revisions != {cur["revision_id"]}:
            raise EtlError(
                "catalog_revision_mismatch",
                "the names table was built for another revision",
                "run `sportatlas-etl bundle build` and `bundle publish` again",
            )
        conn.execute(text("DELETE FROM catalog.club_name"))
        raw = conn.connection.driver_connection.cursor()  # type: ignore[union-attr]
        with raw.copy("COPY catalog.club_name (revision_id, reg_key, name_rev, display_name, withheld) FROM STDIN") as copy:
            for r in names.itertuples(index=False):
                copy.write_row([r.revision_id, int(r.reg_key), int(r.name_rev), r.display_name, bool(r.withheld)])
    say(log_tag, f"catalogue names loaded for {cur['revision_id']}: {len(names)} rows, {int(names['withheld'].sum())} withheld")
    return len(names)
