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


def publish_version(frame, engine, table, schema, version_id, file_hash):
    """Publish a processed copy and its receipt atomically; retries do not duplicate it."""
    validate(frame)
    identifier(table)
    identifier(schema)
    if table == "icv_publications":
        raise ValueError("Nome reservado para o registro de publicações")
    stored = frame.to_crs(epsg=4674)
    validate(stored)
    if stored.geometry.name != "geometry":
        stored = stored.rename_geometry("geometry")
    receipt = f'"{schema}"."icv_publications"'
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                     {"key": schema + ":icv_publications"})
        conn.execute(text(f"""CREATE TABLE IF NOT EXISTS {receipt} (
            version_id text PRIMARY KEY, file_hash text NOT NULL,
            table_name text NOT NULL UNIQUE, srid integer NOT NULL,
            records bigint NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
        )"""))
        previous = conn.execute(text(f"SELECT * FROM {receipt} WHERE version_id=:version"),
                                {"version": version_id}).mappings().first()
        if previous:
            if previous["file_hash"] != file_hash or previous["table_name"] != table:
                raise ValueError("Esta versão já foi enviada com outro arquivo ou tabela")
            exists = conn.execute(text("SELECT to_regclass(:name)"),
                                  {"name": f'"{schema}"."{table}"'}).scalar_one()
            if exists is None:
                raise ValueError("Tabela publicada não encontrada; confira o banco antes de reenviar")
            return dict(table=table, schema=schema, srid=4674,
                        records=previous["records"], already_published=True)
        stored.to_postgis(table, conn, schema=schema, if_exists="fail", index=False)
        conn.execute(text(f"""INSERT INTO {receipt}
            (version_id,file_hash,table_name,srid,records)
            VALUES (:version,:hash,:table,4674,:records)"""),
                     {"version": version_id, "hash": file_hash, "table": table, "records": len(stored)})
    return dict(table=table, schema=schema, srid=4674, records=len(stored), already_published=False)
