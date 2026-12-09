from datetime import date

import pytest

from sportatlas_app import metrics
from sportatlas_app.etl import names


def test_default_base():
    d = [date(2019, 7, 31), date(2025, 8, 21), date(2025, 11, 20), date(2026, 9, 25)]
    assert metrics.default_base_index(d, 3) == 1  # 25.09.2026 -> 21.08.2025
    assert metrics.default_base_index(d, 2) == 0
    assert metrics.default_base_index(d, 0) == 0  # first version: itself
    assert metrics.default_base_index(d, 1) == 0  # nothing 12 months earlier except the first


def test_change_pct_rank_flows():
    assert metrics.change(53, 50) == 3
    assert metrics.change_pct(53, 50) == pytest.approx(0.06)
    assert metrics.change_pct(11, 9) is None
    assert metrics.rank(10, [12, 10, 10, 3]) == 2
    assert metrics.rank(3, [12, 10, 10, 3]) == 4
    assert metrics.flows(None, {"a", "b"}) == (2, 0)
    assert metrics.flows({"a", "b"}, {"b", "c", "d"}) == (2, 1)


def test_axis_breaks_only_over_long_gaps():
    d = [date(2020, 10, 31), date(2020, 12, 31), date(2021, 1, 31), date(2022, 3, 31), date(2022, 4, 30), date(2025, 1, 31), date(2025, 2, 28)]
    assert metrics.axis_breaks(d) == [(2, 3), (4, 5)]


def test_names_and_slugs():
    assert names.slugify("футбол") == "futbol"
    assert names.slugify("плувни спортове") == "pluvni-sportove"
    assert names.slugify("шахмат") == "shahmat"
    assert names.slugify("България") == "balgaria"
    assert names.sport_short("кик-бокс и муай-тай") == "кик-бокс"
    assert names.federation_short("Българска федерация по волейбол") == "БФ по волейбол"
    assert names.federation_short("Български футболен съюз") == "Български футболен съюз"
    assert names.unique_slugs(["а б", "а-б"]) == {"а б": "a-b", "а-б": "a-b-2"}


def test_geometry_checks_block_wrong_counts(tmp_path):
    from fixtures import synthetic
    from sportatlas_app.etl.reference import ReferenceError, build_geometry

    gdf = synthetic.municipality_polygons().iloc[:-1]
    names_m = {c: n for c, n, _ in synthetic.municipalities()}
    names_d = dict(zip(synthetic.district_codes(), synthetic.DISTRICT_NAMES))
    with pytest.raises(ReferenceError):
        build_geometry(gdf, names_m, names_d, tmp_path)
