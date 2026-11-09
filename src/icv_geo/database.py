"""PostGIS transacional; criação de tabela por padrão, sem substituição destrutiva."""

import re

import geopandas as gpd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from .validation import validate


def identifier(value):
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", value):
        raise ValueError("Identificador SQL inválido")
    return value


def engine_from_url(url):
    if not url:
        raise ValueError("ICV_DATABASE_URL ausente")
    parsed = make_url(url)
    if parsed.drivername != "postgresql+psycopg":
        raise ValueError("Use o driver postgresql+psycopg")
    return create_engine(
        parsed, pool_pre_ping=True, hide_parameters=True, connect_args={"connect_timeout": 10}
    )


def healthcheck(engine):
    with engine.connect() as connection:
        return connection.execute(text("SELECT PostGIS_Version()")).scalar_one()


def write_table(frame, engine, table, schema="public"):
    validate(frame)
    if frame.geometry.name != "geometry":
        frame = frame.rename_geometry("geometry")
    identifier(table)
    identifier(schema)
    if frame.crs.to_epsg() is None:
        raise ValueError("Persistência exige SRID EPSG reconhecido nesta versão")
    with engine.begin() as connection:
        frame.to_postgis(table, connection, schema=schema, if_exists="fail", index=False)


def read_table(engine, table, schema="public"):
    identifier(table)
    identifier(schema)
    # Identificadores restritos acima; não aceita SQL arbitrário ou filtros interpolados.
    query = text(f'SELECT * FROM "{schema}"."{table}"')
    with engine.connect() as connection:
        result = gpd.read_postgis(query, connection, geom_col="geometry")
    return validate(result)
