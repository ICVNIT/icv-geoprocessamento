"""Leitura de bases publicadas em planilha (Excel ou CSV) com coordenadas.

Alguns órgãos (AM, AP, CE) publicam as bases em planilha, com a localização em colunas de
latitude e longitude ou num texto de coordenadas ("09º33'29,02"S E 67º20'46,81"W"). Até aqui,
o ICV convertia essas planilhas em pontos à mão antes do ModelBuilder (arquivos "_rev"). Este
módulo faz essa conversão dentro do fluxo:

    1. acha a linha de cabeçalho (algumas planilhas têm um título antes dela);
    2. acha as colunas de latitude e longitude ou, se não houver, a coluna de coordenadas;
    3. interpreta graus/minutos/segundos ou graus decimais, com vírgula ou ponto;
    4. corrige os casos comuns de digitação: longitude sem sinal (no Brasil é sempre oeste),
       latitude e longitude trocadas e hemisfério da latitude não informado.

Linhas sem coordenada legível ficam sem geometria e aparecem nos descartes do fluxo.
"""

import re
import unicodedata

import numpy as np
from pathlib import Path

import pandas as pd

EXTENSOES_TABELA = (".xlsx", ".xls", ".csv")

# Faixas do território brasileiro (com folga): latitude entre -34 e +6, longitude entre -75 e -28.
LAT_MAX = 34.5
LON_MIN, LON_MAX = 27.0, 75.0


def _normal(nome):
    sem_acento = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sem_acento.casefold())


# ---------------------------------------------------------------- leitura da planilha

def _ler_csv(caminho, codificacao=None):
    for enc in ([codificacao] if codificacao else ["utf-8-sig", "latin1"]):
        try:
            with open(caminho, encoding=enc) as arq:
                primeira = arq.readline()
            sep = ";" if primeira.count(";") >= primeira.count(",") else ","
            return pd.read_csv(caminho, sep=sep, encoding=enc, header=None, dtype=object)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Não foi possível ler {caminho} como texto (UTF-8 ou Latin-1).")


def _ler_excel(caminho, aba):
    """Lê .xlsx/.xls com o leitor que estiver instalado (o padrão do pandas muda entre versões)."""
    motores = ["openpyxl", "calamine"] if caminho.lower().endswith(".xlsx") else ["xlrd", "calamine"]
    for motor in motores:
        try:
            return pd.read_excel(caminho, sheet_name=aba or 0, header=None, dtype=object, engine=motor)
        except ImportError:
            continue
    raise ImportError(f"Para ler {Path(caminho).name} instale um leitor de Excel no ambiente: "
                      "pip install xlrd openpyxl (ou rode o instalar.bat)")


def ler_planilha(caminho, codificacao=None, aba=None):
    """Lê a planilha e devolve a tabela com o cabeçalho certo (pula títulos acima dele)."""
    caminho = str(caminho)
    if caminho.lower().endswith(".csv"):
        bruta = _ler_csv(caminho, codificacao)
    else:
        bruta = _ler_excel(caminho, aba)
    bruta = bruta.dropna(how="all").dropna(axis=1, how="all")
    preenchidas = bruta.notna().sum(axis=1)
    linha_cab = preenchidas.index[preenchidas >= max(2, 0.6 * preenchidas.max())][0]
    cab = [str(v).strip() if pd.notna(v) else f"coluna_{i}" for i, v in enumerate(bruta.loc[linha_cab])]
    tabela = bruta.loc[bruta.index > linha_cab].copy()
    tabela.columns = cab
    return tabela.reset_index(drop=True)


# ---------------------------------------------------------------- coordenadas

def _limpar(texto):
    t = str(texto)
    for a in "’‘′´`":
        t = t.replace(a, "'")
    for a in "”“″":
        t = t.replace(a, '"')
    t = t.replace("''", '"')
    for a in "º˚ᵒ":
        t = t.replace(a, "°")
    t = re.sub(r"(?<=\d),(?=\d)", ".", t)              # vírgula decimal
    t = re.sub(r"(\d+\.\d+)[ ]+(\d{2,})\b(?!\s*°)", r"\1\2", t)   # "1.06922 40" -> "1.0692240"
    t = re.sub(r"(\d+)\"(\d+)", r"\1.\2\"", t)          # 48"164 -> 48.164"
    return t


_DMS = re.compile(
    r"(-?\d+(?:\.\d+)?)\s*°\s*"                     # graus
    r"(?:(\d+(?:\.\d+)?)\s*['\"]?\s*)?"             # minutos
    r"(?:(\d+(?:\.\d+)?)\s*['\"]*\s*)?"             # segundos
    r"(?:([NSWOLE])(?![A-Za-z]))?")                  # hemisfério


def _graus(g, m, s):
    sinal = -1 if str(g).startswith("-") else 1
    v = abs(float(g)) + (float(m) / 60 if m else 0) + (float(s) / 3600 if s else 0)
    return sinal * v


def _valores_do_texto(texto):
    """Devolve até dois valores [(número, hemisfério ou None, tinha_sinal)] lidos do texto."""
    t = _limpar(texto)
    achados = [(_graus(g, m, s), h, g.startswith("-")) for g, m, s, h in _DMS.findall(t)]
    if len(achados) >= 2:
        return achados[:2]
    nums = re.findall(r"(?<![\d.])(-?\d+\.\d+|-?\d+)(?![\d.])", t)
    nums = [n for n in nums if abs(float(n)) <= 180]
    if len(nums) >= 2:
        return [(float(n), None, n.startswith("-")) for n in nums[:2]]
    return None


def _um_valor(v):
    """Uma coordenada numa célula: número decimal (com vírgula ou ponto) ou graus/min/seg."""
    t = _limpar(v).strip()
    try:
        x = float(t)
        return x, None, x < 0
    except ValueError:
        pass
    d = _DMS.findall(t)
    if d:
        g, m, s, h = d[0]
        return _graus(g, m, s), (h or None), g.startswith("-")
    return None


def interpretar(lat_bruta=None, lon_bruta=None, texto=None):
    """Converte para (lat, lon, ambígua). `ambígua` = hemisfério da latitude não informado."""
    if texto is not None:
        valores = _valores_do_texto(texto)
    else:
        valores = []
        for v in (lat_bruta, lon_bruta):
            if v is None or (isinstance(v, float) and np.isnan(v)) or str(v).strip() == "":
                return None
            if isinstance(v, (int, float, np.integer, np.floating)):
                valores.append((float(v), None, float(v) < 0))
                continue
            lido = _um_valor(v)
            if lido is None:
                return None
            valores.append(lido)
    if not valores or len(valores) < 2:
        return None
    (a, ha, sa), (b, hb, sb) = valores
    # a coordenada com valor absoluto maior que a faixa de latitudes é a longitude
    if abs(a) > LAT_MAX and abs(b) <= LAT_MAX:
        (a, ha, sa), (b, hb, sb) = (b, hb, sb), (a, ha, sa)
    lat, lon = a, b
    if not (LON_MIN <= abs(lon) <= LON_MAX) or abs(lat) > LAT_MAX:
        return None
    lon = -abs(lon)                      # todo o Brasil fica a oeste de Greenwich
    ambigua = False
    if ha in ("N", "S"):
        lat = abs(lat) if ha == "N" else -abs(lat)
    elif not sa:
        ambigua = lat != 0
    return lat, lon, ambigua


def colunas_coordenadas(tabela, lat=None, lon=None, coordenadas=None):
    """Escolhe as colunas de coordenadas: as do config, ou latitude/longitude, ou a de texto."""
    nomes = {_normal(c): c for c in tabela.columns}
    if lat and lon:
        return nomes[_normal(lat)], nomes[_normal(lon)], None
    if coordenadas:
        return None, None, nomes[_normal(coordenadas)]
    for cl, co in (("latitude", "longitude"), ("latitudedd", "longitudedd"), ("lat", "lon"),
                   ("lat", "long"), ("latcentro", "longcentr"), ("latcentro", "longcentro"), ("y", "x")):
        if cl in nomes and co in nomes:
            return nomes[cl], nomes[co], None
    # nomes compostos, como LATITUDE_PONTO_CENTR_EMPREEND / LONGITUDE_PONTO_CENTR_EMPREEND (SINAFLOR, AP)
    lats = [c for n, c in nomes.items() if n.startswith("latitude")]
    lons = [c for n, c in nomes.items() if n.startswith("longitude")]
    if len(lats) == 1 and len(lons) == 1:
        return lats[0], lons[0], None
    texto = [c for c in tabela.columns if "coordenad" in _normal(c)]
    if texto:
        return None, None, texto[0]
    raise KeyError("A planilha não tem colunas de latitude/longitude nem de coordenadas. "
                   f"Colunas: {list(tabela.columns)}")


def coordenadas_da_tabela(tabela, lat=None, lon=None, coordenadas=None):
    """Devolve DataFrame com lat, lon e ambigua (NaN onde a coordenada não pôde ser lida)."""
    col_lat, col_lon, col_txt = colunas_coordenadas(tabela, lat, lon, coordenadas)
    saida = []
    for _, linha in tabela.iterrows():
        r = (interpretar(texto=linha[col_txt]) if col_txt and pd.notna(linha[col_txt])
             else interpretar(linha[col_lat], linha[col_lon]) if col_lat else None)
        saida.append(r if r else (np.nan, np.nan, False))
    return pd.DataFrame(saida, columns=["lat", "lon", "ambigua"], index=tabela.index), (col_lat, col_lon, col_txt)
