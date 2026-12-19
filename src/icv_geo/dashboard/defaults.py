"""Explicit source bindings and reusable IBGE 2024 references."""
import unicodedata
from .current_recipes import CURRENT_RECIPES as RECIPES
from .source_matching import identify
from .boundary_library import SCOPES, identifier, materialize


def normalized(value):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", value.casefold())
                            if not unicodedata.combining(c)).split())


ALIASES = {
    "bra_asv": ["ASVs IBAMA", "ASVs IBAMA/PAMGIA", "ASVs Sinaflor"],
    "bra_ibama_embargo": ["Embargos IBAMA", "Embargos IBAMA/PAMGIA"],
    "bra_icmbio_embargo": ["Embargos ICMBio"],
    "bra_asv_filtered": ["ASVs IBAMA preparadas — filtradas"],
    "bra_asv_unused": ["ASVs IBAMA preparadas — não aproveitadas"],
    "es_embargo": ["Embargos IDAF", "Fiscalizações IDAF", "Fiscalizações IDAF revisadas"],
    "go_ipe": ["ASVs IPÊ", "ASV IPÊ"],
    "go_sga": ["ASVs SGA", "Licenças SGA"],
    "go_embargo": ["Embargos poligonais", "Embargos SEMAD"],
    "mt_asv": ["ASVs SEMA", "ASVs SEMA — filtradas"],
    "mt_embargo": ["Embargos SEMA"],
    "pi_asv": ["ASVs SIGA", "ASVs SIGA · revisada recebida"],
    "pi_embargo": ["Embargos"],
    "mg_ief": ["ASVs IEF", "MG IEF"],
    "mg_feam": ["ASVs FEAM", "MG FEAM"],
}


def source_key(record):
    return "source:" + record["uf"] + ":" + normalized(record["source"])


def resolve(catalog, record):
    if record["stage"] == "reference" or record.get("routine_flow"):
        return dict(workflow=None, limite=None)
    key = catalog.default(source_key(record))
    if not key:
        for candidate in RECIPES:
            aliases = ALIASES.get(candidate, [])
            spec = RECIPES[candidate]
            if spec["uf"] == record["uf"] and normalized(record["source"]) in {
                normalized(v) for v in aliases + [spec["label"]]
            }:
                key = candidate
                break
    limit = catalog.default("ibge2024:" + record["uf"])
    if not limit and record["uf"] in SCOPES:
        limit = identifier(record["uf"])
    detected = identify(record)
    if key and RECIPES.get(key,{}).get('stage_kind'):
        return dict(workflow=key,limite=limit)
    if detected and detected.get("standard") and key == detected["workflow"]:
        return dict(workflow=key, limite=limit)
    if detected and detected.get("standard") and key and key != detected["workflow"]:
        return dict(workflow=key, limite=limit, message="Mantido o fluxo informado. Confira a sugestão por conteúdo: " + detected["message"])
    if detected is not None:
        saved = catalog.default(source_key(record))
        if not detected['workflow'] and saved in detected.get('choices', []):
            detected.update(workflow=saved, message='Fluxo escolhido pelo operador entre as opções compatíveis com este arquivo.')
        if detected['workflow'] and key and key != detected['workflow']:
            detected['message'] += ' O nome/padrão anteriormente informado para a fonte era diferente; o processamento usará o fluxo compatível com este arquivo.'
        return dict(detected, limite=limit)
    return dict(workflow=key, limite=limit)


def configure(catalog, record, body):
    key = body.get("workflow")
    detected = identify(record)
    if not RECIPES.get(key,{}).get('stage_kind') and detected is not None and key not in ([detected['workflow']] if detected['workflow'] else detected.get('choices', [])):
        raise ValueError(detected['message'] + ' Não é possível associar um fluxo incompatível a este arquivo.')
    if record["stage"] == "reference" or key not in RECIPES or RECIPES[key]["uf"] != record["uf"]:
        raise ValueError("Escolha o fluxo correspondente à fonte e ao estado.")
    if not RECIPES[key].get("biomes") and body.get("confirm_ibge2024") is not True:
        raise ValueError("Confirme que a referência corresponde ao limite estadual IBGE 2024.")
    if RECIPES[key].get("biomes"):
        catalog.set_default(source_key(record), key)
        return
    requested_limit = body.get("limite") or (identifier(record["uf"]) if record["uf"] in SCOPES else None)
    if not requested_limit:
        raise ValueError("Importe e selecione o limite nacional IBGE 2024 como referência BRA.")
    if requested_limit == identifier(record["uf"]):
        limit = materialize(catalog, record["uf"])
    else:
        limit = catalog.get(requested_limit)
    if limit["stage"] != "reference" or limit["uf"] != record["uf"]:
        raise ValueError("O limite deve ser uma referência do mesmo estado.")
    catalog.set_default(source_key(record), key)
    catalog.set_default("ibge2024:" + record["uf"], limit["id"])


def apply(catalog, record, body):
    binding = resolve(catalog, record)
    if binding.get('message') and not binding['workflow']:
        raise ValueError(binding['message'])
    if binding["workflow"] and RECIPES[binding["workflow"]].get("biomes"):
        if body.get("workflow") and body["workflow"] != binding["workflow"]:
            raise ValueError("O fluxo enviado difere do padrão obrigatório desta fonte.")
        inputs = dict(body.get("inputs") or {})
        selected_biomes = inputs.get("biomas") or identifier("BIOMAS")
        if selected_biomes == identifier("BIOMAS"):
            materialize(catalog, "BIOMAS")
            body = dict(body, confirm_biomes_2019=True)
        inputs.update(base=record["id"], biomas=selected_biomes)
        return dict(body, workflow=binding["workflow"], inputs=inputs)
    if not binding["workflow"] or not binding["limite"]:
        raise ValueError("Configure uma vez o fluxo desta fonte e o limite IBGE 2024 do estado.")
    if body.get("workflow") and body["workflow"] != binding["workflow"]:
        raise ValueError("O fluxo enviado difere do padrão obrigatório desta fonte.")
    inputs = dict(body.get("inputs") or {})
    if inputs.get("limite") and inputs["limite"] != binding["limite"]:
        raise ValueError("O limite enviado difere do padrão IBGE 2024 do estado.")
    if binding["limite"] == identifier(record["uf"]):
        materialize(catalog, record["uf"])
    if not RECIPES[binding['workflow']].get('stage_kind'):
        inputs.setdefault('base',record['id'])
    inputs['limite']=binding['limite']
    return dict(body, workflow=binding["workflow"], inputs=inputs)
