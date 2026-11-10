import os
from uuid import uuid4

import pytest
from sqlalchemy import text

from icv_geo.database import engine_from_url, healthcheck, identifier, read_table, write_table, publish_version


@pytest.mark.parametrize("name", ["x; DROP TABLE x", 'a"b', "a.b", "x-y", "x" * 64])
def test_identifiers_reject_sql(name):
    with pytest.raises(ValueError):
        identifier(name)


def test_missing_url():
    with pytest.raises(ValueError):
        engine_from_url(None)


@pytest.mark.integration
def test_postgis_roundtrip(polygons):
    url = os.getenv("ICV_TEST_DATABASE_URL")
    if not url:
        pytest.skip("ICV_TEST_DATABASE_URL não definido; PostGIS real não testado")
    engine = engine_from_url(url)
    schema = "test_" + uuid4().hex
    try:
        assert healthcheck(engine)
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        write_table(polygons, engine, "features", schema)
        result = read_table(engine, "features", schema).sort_values("id")
        assert result.crs == polygons.crs
        assert result.id.tolist() == polygons.id.tolist()
        assert result.geometry.reset_index(drop=True).geom_equals(polygons.geometry).all()
        with pytest.raises(ValueError):
            write_table(polygons, engine, "features", schema)
        assert len(read_table(engine, "features", schema)) == 2
        from icv_geo.dashboard.service import AREA_CRS
        projected = polygons.to_crs(AREA_CRS).assign(area_ha=[1.5, 2.5], author_dat=[None, '2026-09-01'], expira_dat=['2030-01-01', '2030-01-01'])
        published = publish_version(projected, engine, "processed", schema, "v1", "hash1")
        assert published["records"] == 2 and not published["already_published"]
        stored = read_table(engine, "processed", schema).sort_values("id")
        assert stored.crs.to_epsg() == 4674
        assert stored.area_ha.tolist() == [1.5, 2.5]
        assert stored.author_dat.isna().tolist() == [True, False]
        assert stored.expira_dat.tolist() == ['2030-01-01', '2030-01-01']
        with engine.connect() as connection:
            assert connection.execute(text(f'SELECT count(*) FROM "{schema}".processed WHERE author_dat IS NULL')).scalar_one() == 1
        assert publish_version(projected, engine, "processed", schema, "v1", "hash1")["already_published"]
        with pytest.raises(ValueError):
            publish_version(projected, engine, "processed", schema, "v2", "hash2")
        with engine.connect() as connection:
            assert connection.execute(text(f'SELECT count(*) FROM "{schema}".icv_publications')).scalar_one() == 1
        with pytest.raises(ValueError):
            publish_version(projected, engine, "another", schema, "v1", "hash1")

    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()
