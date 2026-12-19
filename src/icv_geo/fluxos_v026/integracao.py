"""Integração com o histórico: tradução dos scripts "01/02 - Integração_..." do ModelBuilder.

Todo mês, a base nacional do mês (saída da consolidação) é integrada à base histórica do mês
anterior, que reúne tudo o que já foi publicado, inclusive as bases passivas e as de anos
anteriores:

    RepairGeometry das duas -> mantém só os campos listados no script -> Erase: tira do histórico
    as áreas cobertas pela base atual -> Merge (histórico apagado + base atual) -> RepairGeometry
    -> (embargos) recalcula a área

Assim, onde há dado novo, vale o dado novo; onde não há, o histórico continua. A base resultante
vira o histórico do mês seguinte.

Configuração (seção com o nome da integração no config.toml):

    historico = 'caminho\\da\\base_com_historico_do_mes_anterior.shp'
    atual = 'caminho\\da\\base_do_mes.shp'   # opcional: sem ela, usa a consolidação do mês
                                              # gravada na pasta de saída
"""

import fnmatch
import logging
from pathlib import Path

import geopandas as gpd
import pandas as pd

from . import comum
from .consolidacao import CONSOLIDACOES
from .fluxos import CAMPOS_PESSOAIS

log = logging.getLogger("icv")

_EMB = ["source", "uf", "source_cod", "src_cd_pro", "descriptio", "embargo_dt", "charged_at", "dat_d_base",
        "transparen", "embarg_are", "jurisdicti"]
_ASV = ["source", "uf", "source_cod", "src_cd_pro", "descriptio", "author_dat", "expira_dat", "dat_d_base",
        "transparen", "asv_area", "jurisdicti"]

INTEGRACOES = {
    "br_embargos_poligono_historico": dict(
        script="01 - Integração_Embargos_Poligonos.py", consolidacao="br_embargos_poligono", geo="poligono",
        campos_atual=_EMB, campos_historico=_EMB, recalcular_area=True),
    "br_embargos_ponto_historico": dict(
        script="01 - Integração_Embargos_Pontos.py", consolidacao="br_embargos_ponto", geo="ponto",
        campos_atual=_EMB + ["buff_raio"], campos_historico=_EMB + ["buff_raio"], recalcular_area=True),
    # Os dois scripts de ASV não recalculam a área nem reprojetam. O de pontos mantém detentor e
    # CPF/CNPJ só na base atual e não lista buff_raio (seguido como está no script).
    "br_asvs_ponto_historico": dict(
        script="02 - Integração_ASVs_Pontos.py", consolidacao="br_asvs_ponto", geo="ponto",
        campos_atual=["detentor", "cpf_cnpj_d"] + _ASV, campos_historico=_ASV, recalcular_area=False),
    "br_asvs_poligono_historico": dict(
        script="02 - Integração_ASVs_Poligonos.py", consolidacao="br_asvs_poligono", geo="poligono",
        campos_atual=_ASV, campos_historico=_ASV, recalcular_area=False),
}


class BaseAusente(Exception):
    """A base com histórico ainda não está na pasta: a integração é pulada, sem erro."""


def _historico(nome, valor):
    """Caminho da base com histórico. Aceita * no nome (ex.: br_asvs_*poligonos*com_historico*):
    vale o arquivo mais recente que combinar, em qualquer lugar de bases (inclusive dentro de zip)."""
    if comum.DESKTOP.get() is not None:
        return Path(valor)
    caminho = Path(valor)
    nome_arq = comum.PureWindowsPath(str(valor)).name
    if "*" in nome_arq:
        padrao = comum._chave(nome_arq)
        achados = [a for a in comum._indice_bases() if fnmatch.fnmatch(a[0], padrao)
                   and not any(x in a[0] for x in ("nao_aproveitad", "nao_utilizad", "não_aproveitad", "não_utilizad"))]
        if not achados:
            raise BaseAusente(f"nenhum arquivo em bases com o nome {nome_arq}")
        achados.sort(key=lambda a: Path(a[1]).stat().st_mtime, reverse=True)
        escolhido = comum.PureWindowsPath(achados[0][2] or achados[0][1]).name
        log.info("  base com histórico: %s", escolhido)
        return Path(caminho.parent, escolhido)
    try:
        comum.localizar(caminho)
    except FileNotFoundError:
        raise BaseAusente(f"{nome_arq} não está em bases")
    return caminho


def _manter(gdf, campos, nome):
    """DeleteField (KEEP_FIELDS): fica só com os campos listados (nomes sem diferenciar maiúsculas)."""
    por_nome = {c.lower(): c for c in gdf.columns}
    faltam = [c for c in campos if c.lower() not in por_nome]
    if faltam:
        log.warning("  %s: campos ausentes, ficam em branco: %s", nome, ", ".join(faltam))
    dados = {c: (gdf[por_nome[c.lower()]] if c.lower() in por_nome else None) for c in campos}
    dados.update({c:gdf[c] for c in gdf.columns if c.startswith("_icv_")})
    return gpd.GeoDataFrame(dados, geometry=gdf.geometry.values, crs=gdf.crs, index=gdf.index)


def _base_atual(nome, it, cfg, pasta_saida):
    if cfg.get("atual"):
        return Path(cfg["atual"])
    c = CONSOLIDACOES[it["consolidacao"]]
    achados = sorted(Path(pasta_saida).glob(f"{c['saida']}_consolidado_*_{c['geo']}.shp"))
    if not achados:
        raise ValueError(f"{nome}: rode antes a consolidação {it['consolidacao']} ou informe `atual`.")
    return achados[-1]  # data mais recente (AAAAMMDD no nome)


def executar_integracao(nome, cfg, pasta_saida, versao_mapbiomas=True):
    it = INTEGRACOES[nome]
    relatorio = []
    comum.iniciar_resumo()
    log.info("Integração com o histórico %s (%s)", nome, it["script"])
    if not cfg.get("historico"):
        raise ValueError(f"{nome}: informe `historico` (base com histórico do mês anterior) no config.toml.")

    caminho_hist = _historico(nome, cfg["historico"])
    caminho_atual = _base_atual(nome, it, cfg, pasta_saida)
    log.info("  base atual: %s", caminho_atual)
    atual = comum.ler_saida(caminho_atual) if Path(caminho_atual).suffix.lower() == ".shp" else comum.ler_camada(caminho_atual)
    historico = comum.ler_camada(caminho_hist)
    if comum.INSPECIONAR.get():
        comum.INSPECIONAR.get()(atual, "base")
        comum.INSPECIONAR.get()(historico, "historico")
    relatorio += [dict(etapa=f"leitura base atual {Path(caminho_atual).name}", registros=len(atual)),
                  dict(etapa=f"leitura histórico {caminho_hist.name}", registros=len(historico))]

    historico = comum.reparar(historico.to_crs(comum.ALBERS), relatorio, "histórico")
    historico = _manter(historico, it["campos_historico"], "histórico")
    atual = comum.reparar(atual.to_crs(comum.ALBERS), relatorio, "base atual")
    atual = _manter(atual, it["campos_atual"], "base atual")

    # Erase: onde a base atual tem dado, sai o histórico
    historico = comum.subtrair(historico, atual, relatorio, "histórico", motivo="coberto pela base atual",
                                tolerancia_m=1e-6 if comum.DESKTOP.get() is not None else 0.0)

    colunas = list(dict.fromkeys(it["campos_atual"] + it["campos_historico"]))
    total = gpd.GeoDataFrame(pd.concat([historico, atual], ignore_index=True), crs=comum.ALBERS)
    total = total[[c for c in colunas] + [c for c in total.columns if c.startswith("_icv_")] + [total.geometry.name]]
    total = comum.reparar(total, relatorio, "base integrada")
    if it["recalcular_area"] and "embarg_are" in total.columns:
        total["embarg_are"] = comum.area_ha(total)
    relatorio.append(dict(etapa="base integrada", historico=len(historico), atual=len(atual), total=len(total)))

    comum.gravar_descartes(Path(pasta_saida) / "logs", nome)
    data = (atual["dat_d_base"].dropna().astype(str).str[:10].str.replace("-", "").max()
            if "dat_d_base" in atual.columns else "") or "sem_data"
    saida = it["consolidacao"].replace(f"_{it['geo']}", "")
    nome_arq = f"{saida}_{data}_{it['geo']}_com_historico"
    comum.salvar_shapefile(total, pasta_saida, nome_arq, relatorio)
    pessoais = [c for c in CAMPOS_PESSOAIS if c in total.columns]
    if versao_mapbiomas and pessoais:
        comum.salvar_shapefile(total.drop(columns=pessoais), Path(pasta_saida) / "mapbiomas", nome_arq, relatorio)
    return relatorio
