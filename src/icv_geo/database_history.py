"""Publicação em tabelas fixas, com histórico imutável e consultas atuais por UF."""

import json
from datetime import date, datetime

import pandas as pd
from sqlalchemy import text

from .database import identifier
from .validation import validate

THEMES = {"asvs", "embargos", "autos_infracao", "resultados_tecnicos"}
TEXT_FIELDS = [
    "detentor",
    "cpf_cnpj_d",
    "source",
    "uf",
    "source_cod",
    "src_cd_pro",
    "descriptio",
    "author_dat",
    "expira_dat",
    "embargo_dt",
    "charged_at",
    "infrac_dat",
    "dat_d_base",
    "transparen",
    "buff_raio",
    "jurisdicti",
]
AREA_FIELDS = ["asv_area", "embarg_are", "aif_area"]
MARKER = "ICV historico gerenciado v1"


class HistoryError(ValueError):
    """Mensagem de publicação segura para exibição ao operador."""


def _json_value(v):
    if isinstance(v, dict):
        return {str(k): _json_value(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_value(x) for x in v]
    if v is None or pd.isna(v):
        return None
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if hasattr(v, "item"):
        return v.item()
    return v


def _ensure(conn, schema, name, definition):
    qualified = f'"{schema}"."{name}"'
    row = (
        conn.execute(
            text("""SELECT c.relkind, obj_description(c.oid, 'pg_class') AS note
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=:schema AND c.relname=:name"""),
            dict(schema=schema, name=name),
        )
        .mappings()
        .first()
    )
    if row:
        if row["relkind"] != "r" or row["note"] != MARKER:
            raise HistoryError(
                f"{schema}.{name} já existe e não pertence ao histórico gerenciado. Escolha outro schema; nada foi substituído."
            )
        return
    conn.execute(text(f"CREATE TABLE {qualified} ({definition})"))
    conn.execute(text(f"COMMENT ON TABLE {qualified} IS '{MARKER}'"))


def publish_history(
    frame,
    engine,
    *,
    schema,
    view,
    theme,
    scope,
    source_key,
    workflow,
    source_name,
    competence,
    collection_date,
    version_created,
    version_id,
    file_hash,
    level="preparacao",
):
    identifier(schema)
    identifier(view)
    if theme not in THEMES or level not in {
        "preparacao",
        "consolidacao",
        "historico_integrado",
        "consolidacao_pontos", "consolidacao_poligonos", "historico_pontos", "historico_poligonos",
        "nao_utilizadas",
        "tecnica",
    }:
        raise HistoryError("Tema ou etapa de publicação inválidos.")
    if view in THEMES | {"icv_cargas", "icv_consultas"}:
        raise HistoryError(
            "Nome reservado para tabelas do histórico. Use um nome de consulta, como mt_asvs_atual."
        )
    validate(frame, allow_empty=True)
    stored = frame.to_crs(4674)
    validate(stored, allow_empty=True)
    if stored.geometry.name != "geometry":
        stored = stored.rename_geometry("geometry")
    loads = f'"{schema}"."icv_cargas"'
    views = f'"{schema}"."icv_consultas"'
    table = f'"{schema}"."{theme}"'
    binding = dict(view=view, theme=theme, scope=scope, level=level)
    metadata = dict(
        version_id=version_id,
        file_hash=file_hash,
        theme=theme,
        scope=scope,
        source_key=source_key,
        workflow=workflow,
        source_name=source_name,
        competence=competence,
        collection_date=collection_date,
        version_created=version_created,
        level=level,
        records=len(stored),
    )
    with engine.begin() as conn:
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": schema + ":icv_history_v1"},
        )
        conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
        _ensure(
            conn,
            schema,
            "icv_cargas",
            """version_id text PRIMARY KEY, file_hash text NOT NULL,
            tema text NOT NULL, abrangencia text NOT NULL, fonte_chave text NOT NULL, fluxo text NOT NULL,
            fonte text NOT NULL, competencia date NOT NULL, data_obtencao date,
            versao_criada timestamptz NOT NULL, nivel text NOT NULL,
            registros bigint NOT NULL, publicada_em timestamptz NOT NULL DEFAULT now()""",
        )
        _ensure(
            conn,
            schema,
            "icv_consultas",
            """nome text PRIMARY KEY, tema text NOT NULL,
            abrangencia text NOT NULL, nivel text NOT NULL""",
        )
        fields = (
            ", ".join(f'"{f}" text' for f in TEXT_FIELDS)
            + ", "
            + ", ".join(f'"{f}" double precision' for f in AREA_FIELDS)
        )
        _ensure(
            conn,
            schema,
            theme,
            f"""carga_id text NOT NULL REFERENCES {loads}(version_id),
            linha bigint NOT NULL, {fields}, atributos_extras jsonb NOT NULL,
            geometry geometry(Geometry,4674) NOT NULL, PRIMARY KEY(carga_id,linha)""",
        )
        conn.execute(
            text(
                f'CREATE INDEX IF NOT EXISTS "{theme}_geometry_gix" ON {table} USING gist(geometry)'
            )
        )
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS icv_cargas_fonte_idx ON {loads}(tema,abrangencia,nivel,fonte_chave,competencia DESC)"
            )
        )
        old = (
            conn.execute(text(f"SELECT * FROM {loads} WHERE version_id=:version_id"), metadata)
            .mappings()
            .first()
        )
        if old:
            expected = {
                "file_hash": file_hash,
                "tema": theme,
                "abrangencia": scope,
                "fonte_chave": source_key,
                "competencia": competence,
                "nivel": level,
                "data_obtencao": collection_date,
                "fluxo": workflow,
            }
            if any(old[k] != v for k, v in expected.items()):
                raise HistoryError(
                    "Esta versão já está publicada com outro conteúdo ou identificação. Gere nova versão para alterar o histórico."
                )
            count = conn.execute(
                text(f"SELECT count(*) FROM {table} WHERE carga_id=:version_id"), metadata
            ).scalar_one()
            if count != old["registros"]:
                raise HistoryError(
                    "Histórico publicado incompleto no banco. Confira a restauração antes de reenviar."
                )
        else:
            conn.execute(
                text(f"""INSERT INTO {loads}
                (version_id,file_hash,tema,abrangencia,fonte_chave,fluxo,fonte,competencia,data_obtencao,versao_criada,nivel,registros)
                VALUES (:version_id,:file_hash,:theme,:scope,:source_key,:workflow,:source_name,:competence,:collection_date,:version_created,:level,:records)"""),
                metadata,
            )
            columns = TEXT_FIELDS + AREA_FIELDS
            sql = text(f"""INSERT INTO {table} (carga_id,linha,{",".join('"' + f + '"' for f in columns)},atributos_extras,geometry)
                VALUES (:carga_id,:linha,{",".join(":" + f for f in columns)},CAST(:extras AS jsonb),ST_GeomFromWKB(:geom,4674))""")
            batch = []
            for i, (_, row) in enumerate(stored.iterrows()):
                item = {"carga_id": version_id, "linha": i, "geom": row.geometry.wkb}
                for f in columns:
                    value = _json_value(row.get(f))
                    item[f] = str(value) if f in TEXT_FIELDS and value is not None else value
                item["extras"] = json.dumps(
                    {
                        str(c): _json_value(row[c])
                        for c in stored.columns
                        if c not in columns + ["geometry"]
                    },
                    ensure_ascii=False,
                    allow_nan=False,
                )
                batch.append(item)
                if len(batch) == 1000:
                    conn.execute(sql, batch)
                    batch = []
            if batch:
                conn.execute(sql, batch)
        registered = (
            conn.execute(text(f"SELECT * FROM {views} WHERE nome=:view"), binding)
            .mappings()
            .first()
        )
        exists = conn.execute(
            text("SELECT to_regclass(:name)"), {"name": f'"{schema}"."{view}"'}
        ).scalar_one()
        if registered and (registered["tema"], registered["abrangencia"], registered["nivel"]) != (
            theme,
            scope,
            level,
        ):
            raise HistoryError("Esse nome de consulta já está associado a outra UF, tema ou etapa.")
        if exists and not registered:
            raise HistoryError(
                f"{schema}.{view} já existe. Escolha outro nome; nada foi substituído."
            )
        if exists and registered:
            note = conn.execute(text("SELECT obj_description(to_regclass(:name), 'pg_class')"),
                                {'name': f'"{schema}"."{view}"'}).scalar_one()
            if note != MARKER:
                raise HistoryError('A consulta existente não tem a identificação do histórico gerenciado.')
        if not registered:
            conn.execute(text(f"INSERT INTO {views} VALUES (:view,:theme,:scope,:level)"), binding)
        # Literais são dados internos validados, não nomes ou SQL enviados pelo operador.
        if not scope.isalpha() or len(scope) not in (2, 3):
            raise HistoryError("Abrangência inválida.")
        conn.execute(
            text(f'''CREATE OR REPLACE VIEW "{schema}"."{view}" AS
            WITH atuais AS (
                SELECT *, row_number() OVER (PARTITION BY fonte_chave
                    ORDER BY competencia DESC, data_obtencao DESC NULLS LAST, versao_criada DESC, version_id DESC) AS ordem
                FROM {loads} WHERE tema='{theme}' AND abrangencia='{scope}' AND nivel='{level}'
            ) SELECT r.*, c.competencia, c.data_obtencao, c.fluxo, c.fonte, c.abrangencia, c.publicada_em
              FROM {table} r JOIN atuais c ON c.version_id=r.carga_id AND c.ordem=1''')
        )
        conn.execute(text(f"COMMENT ON VIEW \"{schema}\".\"{view}\" IS '{MARKER}'"))
    return dict(
        mode="history",
        table=theme,
        view=view,
        schema=schema,
        srid=4674,
        records=len(stored),
        already_published=bool(old),
        competence=competence.isoformat(),
    )
