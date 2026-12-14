"""Destino estável derivado do fluxo executado, nunca do nome livre da carga."""

from datetime import date
from hashlib import sha256

from .current_recipes import CURRENT_RECIPES
from ..database_history import HistoryError


def target(record, version):
    previous = version.get("publication", {})
    if previous and previous.get("mode") != "history":
        return dict(
            mode="legacy",
            schema=previous.get("schema", "public"),
            view=previous["table"],
            table=previous["table"],
        )
    workflow = version.get("workflow", "")
    spec = CURRENT_RECIPES.get(workflow, {})
    theme = {"ASVs": "asvs", "Embargos": "embargos", "Autos de infração": "autos_infracao"}.get(
        spec.get("theme")
    )
    if not theme:
        theme = "asvs" if workflow in {"bra_asv_filtered", "bra_asv_unused"} else "resultados_tecnicos"
    scope = record["uf"].upper()
    level = "tecnica" if theme == "resultados_tecnicos" else "preparacao"
    if spec.get("prepared") and (
        "merge" in spec.get("engine_flow", "") or "consolidar" in spec.get("engine_flow", "")
    ):
        level = "consolidacao"
    if workflow == "bra_asv_unused":
        level = "nao_utilizadas"
    if spec.get('stage_kind'):
        level = 'consolidacao' if spec['stage_kind']=='consolidacao' else 'historico_integrado'
    suffix = {"consolidacao": "_consolidado", "nao_utilizadas": "_nao_utilizadas"}.get(level, "")
    if spec.get('stage_kind'):
        suffix=('_pontos' if spec['points'] else '_poligonos')+('_consolidado' if level=='consolidacao' else '_historico_integrado')
        level=('consolidacao_' if spec['stage_kind']=='consolidacao' else 'historico_')+('pontos' if spec['points'] else 'poligonos')
    source = workflow or sha256(record["source"].strip().casefold().encode()).hexdigest()[:24]
    if workflow == "bra_asv_filtered":
        source = "bra_asv"
    return dict(
        mode="history",
        schema=previous.get("schema", "icv"),
        table=theme,
        view=previous.get("view", f"{scope.lower()}_{theme}{suffix}_atual"),
        theme=theme,
        scope=scope,
        level=level,
        source_key=f"{scope}:{source}",
        workflow=workflow or "preparacao_tecnica",
    )


def history_metadata(record, version):
    month = record.get("month")
    try:
        competence = date.fromisoformat(month + "-01")
    except (TypeError, ValueError):
        raise HistoryError(
            "Informe e salve a competência da carga antes de enviar ao PostgreSQL."
        ) from None
    dates = version.get("dates", {})
    obtained = dates.get("base") or record.get("collection_date")
    return dict(
        competence=competence,
        collection_date=date.fromisoformat(obtained) if obtained else None,
        version_created=version["created"],
        source_name=record["source"],
    )
