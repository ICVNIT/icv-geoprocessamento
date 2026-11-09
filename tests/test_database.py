import os
from uuid import uuid4

import pytest
from sqlalchemy import text

from icv_geo.database import engine_from_url, healthcheck, identifier, read_table, write_table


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
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()
