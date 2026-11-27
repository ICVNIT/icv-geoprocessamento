"""Preparação dos KML do Piauí (tradução dos scripts R do ICV).

Os KML da SEMAR-PI trazem os atributos dentro de uma tabela HTML no campo de
descrição. Os scripts R (ASVs_PI_SIGA_KML_atualizado.R, ASVs_PI_ANTES_SIGA_KML_atualizado.R
e embargos_PI.R) separam as células pela posição e convertem as datas. Aqui fazemos o
mesmo. Se a base já for a versão revisada (_rev.shp), ela é usada como está.
"""

import html
import re

import pandas as pd

from .datas import data_r, texto

# Ordem das células na tabela HTML de cada KML (igual aos scripts R)
COLUNAS = {
    "embargo": "Num_Auto Autuado Local Municipio Area_ha Descricao Data_Reg".split(),
    "antes": "Numero_da_ Data_da_Em Valida_ate Municipio Detentor_d Area_Autor Volume_Sup".split(),
    "siga": "Numero_da_ Data_da_Em Municipio Valida_ate Detentor_d Area_Autor".split(),
}


def _tem(gdf, nome):
    return any(c.casefold() == nome.casefold() for c in gdf.columns)


def extrair_kml_pi(gdf, tipo):
    gdf = gdf.copy()
    # Já é a base revisada (_rev): só garante o campo "deten" usado pelo script 11
    if _tem(gdf, "Numero_da_") or (tipo == "embargo" and _tem(gdf, "Num_auto")):
        if tipo != "embargo" and not _tem(gdf, "deten"):
            origem = next(c for c in gdf.columns if c.casefold() == "detentor_d")
            gdf["deten"] = gdf[origem]
        return gdf

    descricao = next((c for nome in ("popupinfo", "description") for c in gdf.columns if c.casefold() == nome), None)
    if descricao is None:
        raise ValueError("PI: o KML não tem o campo de descrição com a tabela HTML.")
    colunas = COLUNAS[tipo]
    linhas = []
    for valor in gdf[descricao]:
        celulas = re.findall(r"<td\b[^>]*>(.*?)</td>", texto(valor), re.I | re.S)
        celulas = [" ".join(html.unescape(re.sub(r"<[^>]*>", "", c)).split()) for c in celulas]
        if len(celulas) < len(colunas):
            raise ValueError("PI: a tabela HTML do KML tem menos células que o previsto nos scripts R.")
        linhas.append(celulas[:len(colunas)])
    for i, col in enumerate(colunas):
        gdf[col] = [linha[i] for linha in linhas]
    for col in (["Data_Reg"] if tipo == "embargo" else ["Data_da_Em", "Valida_ate"]):
        gdf[col] = pd.to_datetime(gdf[col].map(lambda v: data_r(v, tipo == "embargo")))
    if tipo != "embargo":
        gdf["deten"] = gdf["Detentor_d"]
    return gdf
