"""Consolidações nacionais: tradução dos scripts "00 - BRASIL" do ModelBuilder.

    00 - BRASIL EMBARGOS - POLÍGONOS   Merge dos estados -> Merge com IBAMA e ICMBio -> SIRGAS 2000
                                       (o Erase das federais sobre as estaduais, presente no
                                       script original, foi retirado a pedido do ICV)
    00 - BR BRASIL EMBARGOS - PONTOS   Merge dos estados -> SIRGAS 2000
    00 - BRASIL ASV - Pontos           Merge -> SIRGAS 2000
    00 - BRASIL ASV - Polígonos        Merge dos estados (exceto BA e PI, que o script não lista)
                                       -> Erase da base federal (IBAMA) sobre as estaduais -> Merge
                                       com a federal -> área recalculada -> SIRGAS 2000

As bases estaduais e federais são as saídas dos fluxos, lidas da pasta de saída: não é
preciso informar caminho. Quando um fluxo foi rodado mais de uma vez com datas-base
diferentes, entra a data mais recente. Bases que não são geradas por nenhum fluxo (as
históricas e passivas que o ICV guarda à parte) entram pela lista `extras` do config.
"""

import logging
import re
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from . import comum
from .fluxos import CAMPOS_EMBARGOS, CAMPOS_ASVS, CAMPOS_PESSOAIS

log = logging.getLogger("icv")

# nome_AAAAMMDD_poligono|ponto[sufixo]
PADRAO = re.compile(r"^(?P<nome>[a-z]{2}_.+?)_(?P<data>\d{8})_(?P<geo>poligono|ponto)(?P<suf>.*)$")

CONSOLIDACOES = {
    "br_embargos_poligono": dict(
        script="00 - BRASIL EMBARGOS - POLÍGONOS.py", tema="embargos", geo="poligono",
        federais=["br_ibama_embargos", "br_icmbio_embargos"], saida="br_embargos"),
    "br_embargos_ponto": dict(
        script="00 - BR BRASIL EMBARGOS - PONTOS.py", tema="embargos", geo="ponto", federais=[],
        saida="br_embargos"),
    "br_asvs_ponto": dict(
        script="00 - BRASIL ASV - Pontos.py", tema="asvs", geo="ponto", federais=[], saida="br_asvs"),
    # Recebido em 10/12/2026. Diferente dos embargos, o script de ASVs mantém o Erase da base
    # federal sobre as estaduais. BA e PI não estão entre as entradas do script.
    "br_asvs_poligono": dict(
        script="00 - BRASIL ASV - Polígonos.py", tema="asvs", geo="poligono", federais=["br_asvs"],
        saida="br_asvs", apagar_federais=True, excluir=["ba_asvs", "pi_asvs"], recalcular_area=True),
}


def saidas_dos_fluxos(pasta, tema, geo):
    """Shapefiles finais dos fluxos na pasta de saída: {(nome, sufixo): (data, caminho)}."""
    achados = {}
    for caminho in Path(pasta).glob(f"*_{tema}*_{geo}*.shp"):
        m = PADRAO.match(caminho.stem)
        if not m or "nao_" in m["suf"] or "historico" in m["suf"] or "consolidado" in m["nome"]:
            continue
        if not m["nome"].endswith(tema):
            continue
        chave = (m["nome"], m["suf"])
        if chave not in achados or m["data"] > achados[chave][0]:
            achados[chave] = (m["data"], caminho)
    return achados


def _ler(caminhos, relatorio):
    partes = []
    for c in caminhos:
        g = comum.ler_saida(c) if Path(c).suffix.lower() == ".shp" else comum.ler_camada(c)
        if comum.INSPECIONAR.get():
            comum.INSPECIONAR.get()(g, Path(c).stem)
        g["_origem"] = Path(c).stem
        relatorio.append(dict(etapa=f"leitura {Path(c).name}", registros=len(g)))
        partes.append(g.to_crs(comum.ALBERS))
    if not partes:
        return None
    return gpd.GeoDataFrame(pd.concat(partes, ignore_index=True), crs=comum.ALBERS)


def executar_consolidacao(nome, cfg, pasta_saida, versao_mapbiomas=True, *, entradas=None):
    c = CONSOLIDACOES[nome]
    relatorio = []
    comum.iniciar_resumo()
    log.info("Consolidação %s (%s)", nome, c["script"])

    achados = entradas if entradas is not None else saidas_dos_fluxos(pasta_saida, c["tema"], c["geo"])
    federais = {k: v for k, v in achados.items() if k[0] in c["federais"]}
    estaduais = {k: v for k, v in achados.items()
                 if not k[0].startswith("br_") and k[0] not in c.get("excluir", [])}
    if not estaduais:
        raise ValueError(f"Nenhuma saída estadual de {c['tema']} ({c['geo']}) em {pasta_saida}. "
                         "Rode os fluxos dos estados antes da consolidação.")
    for (n, suf), (data, caminho) in sorted(estaduais.items()):
        log.info("  entra %s", caminho.name)
    extras = [Path(e) for e in cfg.get("extras", [])]
    for e in extras:
        log.info("  entra (extra) %s", e.name)
    faltam = [f for f in c["federais"] if not any(k[0] == f for k in federais)]
    if faltam:
        raise ValueError(f"Saídas federais ausentes em {pasta_saida}: {faltam}. Rode esses fluxos antes.")

    estados = _ler([v[1] for _, v in sorted(estaduais.items())] + extras, relatorio)  # Merge
    estados["_linha"] = np.arange(len(estados))
    estados = comum.reparar(estados, relatorio, "estados")  # a reprojeção pode invalidar geometrias

    if federais:
        # Embargos: estaduais e federais entram inteiros, sem recorte. Bases estaduais que
        # republicam embargos do IBAMA ou do ICMBio (AM, RR) são consideradas estaduais, porque o
        # órgão estadual analisou e publicou esses dados (orientação do ICV, reunião de 08/12/2026).
        # O script original "00 - BRASIL EMBARGOS - POLÍGONOS" fazia o Erase das bases federais
        # sobre as estaduais; essa etapa foi retirada a pedido do ICV.
        fed = comum.reparar(_ler([v[1] for _, v in sorted(federais.items())], relatorio), relatorio, "federais")
        if c.get("apagar_federais"):
            # ASVs: Erase da base federal sobre as estaduais, como no script
            estados = comum.subtrair(estados, fed, relatorio, "estados", motivo="coberto pela base federal")
        todos = gpd.GeoDataFrame(pd.concat([estados, fed], ignore_index=True), crs=comum.ALBERS)
        if c.get("recalcular_area"):
            # o script grava !shape.area! / 10000 num campo novo, "asv_are", calculado na base em
            # SIRGAS 2000 geográfico (graus ao quadrado); aqui a área em hectares vai no asv_area
            todos["asv_area"] = comum.area_ha(todos)
    else:
        todos = estados

    comum.gravar_descartes(Path(pasta_saida) / "logs", nome)
    colunas = list(CAMPOS_EMBARGOS if c["tema"] == "embargos" else CAMPOS_ASVS)
    if c["geo"] == "ponto":
        colunas.insert(colunas.index("transparen") + 1, "buff_raio")
    for col in colunas:
        if col not in todos.columns:
            todos[col] = None
    contagem = todos["_origem"].value_counts().to_dict()
    relatorio += [dict(etapa=f"consolidado: {k}", registros=v) for k, v in sorted(contagem.items())]
    todos = todos[colunas + [c for c in todos.columns if c.startswith("_icv_")] + [todos.geometry.name]]

    data = max([v[0] for v in achados.values()])
    nome_arq = f"{c['saida']}_consolidado_{data}_{c['geo']}"
    comum.salvar_shapefile(todos, pasta_saida, nome_arq, relatorio)
    if versao_mapbiomas:
        comum.salvar_shapefile(todos.drop(columns=CAMPOS_PESSOAIS), Path(pasta_saida) / "mapbiomas",
                               nome_arq, relatorio)
    return relatorio
