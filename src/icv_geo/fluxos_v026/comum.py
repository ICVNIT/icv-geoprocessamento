"""Etapas comuns a todos os fluxos (as mesmas do ModelBuilder).

    ModelBuilder                     Aqui
    -------------------------------  ----------------------------------------
    leitura das camadas do projeto   ler_camada()
    RepairGeometry                   reparar()
    reprojeção (Environments)        para_albers()  /  saída em SIRGAS 2000
    Erase (desembargos)              subtrair()
    SelectLayerByLocation            dentro_do_limite()
    !shape.area! / 10000             area_ha()
    exportação manual para .shp      salvar_shapefile()
"""

from contextvars import ContextVar
import fnmatch
import json
import logging
import os
import re
import tempfile
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path, PureWindowsPath

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from pyproj import CRS
from pyproj.crs import ProjectedCRS
from pyproj.crs.coordinate_operation import AlbersEqualAreaConversion
from shapely import is_valid_reason, make_valid, prepare, union_all
from shapely.errors import GEOSException

from . import tabelas

log = logging.getLogger("icv")

PASTA_LIMITES = Path(__file__).resolve().parent.parent / "dashboard" / "boundaries"
DESKTOP = ContextVar("icv_fluxos_desktop", default=None)

# Projeção de cálculo: Albers / SIRGAS 2000, parâmetros do IBGE
# (paralelos-padrão -2 e -22, latitude de origem -12, meridiano central -54).
ALBERS = ProjectedCRS(
    name="SIRGAS 2000 / Albers (IBGE)",
    geodetic_crs=CRS.from_epsg(4674),
    conversion=AlbersEqualAreaConversion(-2, -22, -12, -54),
)
# Projeção de saída: SIRGAS 2000 geográfico, como na consolidação do ICV.
SAIDA_CRS = "EPSG:4674"


# ---------------------------------------------------------------- registro dos descartes
# Cada etapa anota aqui os registros que removeu, com o motivo e a geometria original.
# Ao fim do fluxo, a lista é gravada em logs/descartados_<fluxo>.gpkg (sem dados pessoais).
DESCARTES = []

# Resumo do fluxo em execução, usado no relatório de controle (planilha e painel):
# arquivos lidos, arquivos gravados com contagem e área, descartes por motivo.
RESUMO = {}
INSPECIONAR = ContextVar("inspecionar_entrada", default=None)


def iniciar_resumo():
    DESCARTES.clear()
    RESUMO.clear()
    RESUMO.update(entradas=[], saidas=[], descartes={})


def _anotar(gdf, mascara, motivo, etapa, detalhes=None):
    if DESKTOP.get() is not None:
        return DESKTOP.get().excluded(gdf, mascara, motivo, etapa)
    for idx in gdf.index[mascara]:
        geom = gdf.geometry.loc[idx]
        item = dict(linha=int(gdf.loc[idx, "_linha"]) if "_linha" in gdf.columns else -1,
                    motivo=motivo, etapa=etapa,
                    tipo_original=None if geom is None else geom.geom_type,
                    _geom=geom, _crs=gdf.crs)
        if "_origem" in gdf.columns:  # consolidação nacional: arquivo de onde veio o registro
            item["origem"] = gdf.loc[idx, "_origem"]
        if detalhes:
            item.update(detalhes.get(idx, {}))
        DESCARTES.append(item)


def gravar_descartes(pasta, nome_fluxo):
    """Grava os registros descartados (motivo, etapa, linha original e geometria)."""
    if DESKTOP.get() is not None:
        return None
    if not DESCARTES:
        return None
    partes = []
    for crs in {str(d["_crs"]) for d in DESCARTES}:
        grupo = [d for d in DESCARTES if str(d["_crs"]) == crs]
        tabela = pd.DataFrame([{k: v for k, v in d.items() if not k.startswith("_")} for d in grupo])
        # geometria com coordenada vazia/infinita não pode ser reprojetada: fica só a linha da tabela
        geoms = [None if d["motivo"] == "coordenada inválida" else d["_geom"] for d in grupo]
        gdf = gpd.GeoDataFrame(tabela, geometry=geoms, crs=grupo[0]["_crs"])
        try:
            partes.append(gdf.to_crs(SAIDA_CRS))
        except GEOSException:
            # alguma geometria descartada não volta para SIRGAS 2000 (ex.: ponto com coordenada
            # absurda que virou buffer em Albers): fica só a linha da tabela, sem a geometria
            geoms = []
            for g in gdf.geometry:
                try:
                    geoms.append(gpd.GeoSeries([g], crs=gdf.crs).to_crs(SAIDA_CRS).iloc[0])
                except GEOSException:
                    geoms.append(None)
            partes.append(gpd.GeoDataFrame(gdf.drop(columns=gdf.geometry.name), geometry=geoms, crs=SAIDA_CRS))
    todos = gpd.GeoDataFrame(pd.concat(partes, ignore_index=True), crs=SAIDA_CRS)
    Path(pasta).mkdir(parents=True, exist_ok=True)
    caminho = Path(pasta) / f"descartados_{nome_fluxo}.gpkg"
    if caminho.exists():
        try:
            caminho.unlink()
        except PermissionError:
            # arquivo aberto em outro programa (ex.: QGIS): grava com outro nome em vez de parar
            caminho = caminho.with_name(f"descartados_{nome_fluxo}_{datetime.now():%Y%m%d_%H%M%S}.gpkg")
            log.warning("  o arquivo de descartes anterior está aberto em outro programa; gravando em %s",
                        caminho.name)
    todos.to_file(caminho, driver="GPKG")
    RESUMO["descartes"] = todos["motivo"].value_counts().to_dict()
    log.info("  descartes por motivo: %s", RESUMO["descartes"])
    log.info("  detalhes dos descartes em %s", caminho)
    return caminho


# ---------------------------------------------------------------- leitura

# Pasta onde ficam as bases do ICV (definida em [geral] pasta_bases). Quando o caminho do
# config não existe, o arquivo é procurado pelo nome dentro dela, inclusive dentro dos .zip.
PASTA_BASES = None
_INDICE = None
_PARTES = None   # (pasta interna + nome sem extensão) -> [(zip, membro)], para shapefile dividido entre .zip
EXTENSOES = (".shp", ".kml", ".kmz", ".gpkg", ".geojson", ".json", ".gml", ".xlsx", ".xls", ".csv")


def _indice_bases():
    """Lista (uma vez por execução) os arquivos da pasta de bases e o conteúdo dos .zip."""
    global _INDICE, _PARTES
    if _INDICE is None:
        _INDICE, _PARTES = [], {}
        if PASTA_BASES and Path(PASTA_BASES).exists():
            for arq in Path(PASTA_BASES).rglob("*"):
                if "_anteriores" in arq.parts or not arq.is_file():
                    continue
                if arq.suffix.lower() in EXTENSOES:
                    _INDICE.append((_chave(arq.name), str(arq), None))
                elif arq.suffix.lower() == ".zip":
                    # o próprio .zip também é achado pelo nome (ex.: um .zip por ano, em RR)
                    _INDICE.append((_chave(arq.name), str(arq), None))
                    try:
                        with zipfile.ZipFile(arq) as z:
                            for n in z.namelist():
                                _PARTES.setdefault(_chave(str(Path(n).with_suffix(""))), []).append((str(arq), n))
                                if Path(n).suffix.lower() in EXTENSOES + (".zip",):
                                    _INDICE.append((_chave(Path(n).name), str(arq), n))
                    except (zipfile.BadZipFile, OSError):
                        pass
    return _INDICE


def _chave(nome):
    """Nome para comparação: sem diferença de maiúsculas nem da forma de gravar os acentos."""
    return unicodedata.normalize("NFC", nome).casefold()


def combina(nome, padrao):
    """Compara um nome de arquivo com um padrão do config que tem asterisco (sem maiúsculas/acentos)."""
    return fnmatch.fnmatchcase(_chave(nome), _chave(padrao))


def _localizar_padrao(caminho):
    """Nome com asterisco no config: o arquivo mais recente que combinar (de preferência na pasta do config)."""
    padrao = PureWindowsPath(str(caminho)).name
    pasta = Path(PureWindowsPath(str(caminho)).parent.as_posix()) if os.name != "nt" else Path(caminho).parent
    soltos = [a for a in pasta.glob("*") if a.is_file() and combina(a.name, padrao)] if pasta.is_dir() else []
    if soltos:
        escolhido = max(soltos, key=lambda a: a.stat().st_mtime)
        log.info("  %s: usando %s", padrao, escolhido.name)
        return escolhido, None
    achados = [a for a in _indice_bases() if fnmatch.fnmatchcase(a[0], _chave(padrao))]
    if not achados:
        raise FileNotFoundError(f"Nenhum arquivo combina com {padrao} (nem em {PASTA_BASES}).")
    achados.sort(key=lambda a: Path(a[1]).stat().st_mtime, reverse=True)
    _, arquivo, interno = achados[0]
    log.info("  %s: usando %s%s", padrao, Path(arquivo).name, f" → {interno}" if interno else "")
    return Path(arquivo), interno


def localizar(caminho):
    """Devolve o caminho a ler: o do config ou, se não existir, o arquivo de mesmo nome na pasta de bases."""
    if "*" in str(caminho):
        return _localizar_padrao(caminho)
    caminho = Path(caminho)
    if caminho.exists():
        return caminho, None
    if "\\" in str(caminho):   # caminho do Windows lido em outro sistema
        caminho = Path(PureWindowsPath(str(caminho)).as_posix())
        if caminho.exists():
            return caminho, None
    achados = [a for a in _indice_bases() if a[0] == _chave(caminho.name)]
    if not achados:
        # lista o que existe na pasta da mesma UF, para facilitar a correção do config
        pasta_uf = caminho.parent.name.casefold()
        vizinhos = sorted({Path(a[2] or a[1]).name for a in _indice_bases()
                           if pasta_uf in {p.casefold() for p in Path(a[1], a[2] or "").parent.parts}
                           and a[0].endswith((".shp", ".kml", ".zip"))})
        dica = f" Arquivos encontrados em pastas '{caminho.parent.name}': {vizinhos[:20]}" if vizinhos else ""
        raise FileNotFoundError(f"Arquivo não encontrado: {caminho} (nem com esse nome em {PASTA_BASES}).{dica}")
    if len(achados) > 1:
        # vários com o mesmo nome (ex.: um por mês): usa o que mais compartilha pastas com o config
        partes = {p.casefold() for p in caminho.parts}
        achados.sort(key=lambda a: (-len(partes & {p.casefold() for p in Path(a[1], a[2] or "").parts}),
                                    -Path(a[1]).stat().st_mtime))
    _, arquivo, interno = achados[0]
    log.info("  %s não está no caminho do config; usando %s%s", caminho.name, arquivo,
             f" → {interno}" if interno else "")
    return Path(arquivo), interno


def _extrair_shapefile(arquivo, interno, pasta_tmp):
    """Copia o .shp e os arquivos que o acompanham (.shx, .dbf, .prj, .cpg) para uma pasta temporária.

    Quando o Google Drive divide um download grande em vários .zip (drive-download-...-001,
    -002, ...), os arquivos de um mesmo shapefile podem cair em partes diferentes. Por isso
    os acompanhantes são procurados, pela mesma pasta e nome, em todos os .zip da pasta de bases.
    """
    _indice_bases()
    membros = {}
    for z_arq, membro in [(str(arquivo), interno)] + (_PARTES or {}).get(_chave(str(Path(interno).with_suffix(""))), []):
        membros.setdefault(Path(membro).suffix.lower(), (z_arq, membro))  # o mesmo .zip tem preferência
    destino = Path(pasta_tmp) / Path(interno).name
    for ext, (z_arq, membro) in membros.items():
        with zipfile.ZipFile(z_arq) as z:
            destino.with_suffix(Path(membro).suffix).write_bytes(z.read(membro))
    outros = sorted({Path(z).name for z, _ in membros.values()} - {Path(arquivo).name})
    if outros:
        log.info("  partes de %s estavam também em %s", Path(interno).name, ", ".join(outros))
    return destino


def _abrir_zip_tudo(caminho, pasta_tmp):
    with zipfile.ZipFile(caminho) as z:
        z.extractall(pasta_tmp)
    for interno_zip in list(Path(pasta_tmp).rglob("*.zip")):
        with zipfile.ZipFile(interno_zip) as z:
            z.extractall(interno_zip.with_suffix(""))


def _abrir_zip(caminho, interno, pasta_tmp):
    """Extrai um .zip (e .zip dentro dele, como nas bases de GO) e devolve o arquivo vetorial."""
    _abrir_zip_tudo(caminho, pasta_tmp)
    if interno:
        return Path(pasta_tmp) / interno
    vetores = [a for a in Path(pasta_tmp).rglob("*") if a.suffix.lower() in EXTENSOES]
    if len(vetores) > 1:
        # vários arquivos no .zip: vale o que tem o mesmo nome do .zip (ex.: o .zip de pontos com
        # histórico do ICV traz também o shapefile de polígonos)
        mesmo_nome = [a for a in vetores if _chave(a.stem) == _chave(Path(caminho).stem)]
        if len(mesmo_nome) == 1:
            return mesmo_nome[0]
    if len(vetores) != 1:
        nomes = sorted(a.name for a in vetores)
        raise ValueError(f"{caminho.name}: o .zip tem {len(vetores)} camadas {nomes}; "
                         "indique no config qual usar com <entrada>_camada = \"nome\"")
    return vetores[0]


def _ler_tolerante(arquivo, opcoes, nome):
    """Leitura campo a campo, para bases com geometria corrompida ou data impossível no .dbf.

    Geometrias que não podem ser lidas ficam vazias (e saem como "sem geometria"); campos de
    data são lidos como texto e convertidos, e as datas impossíveis (ex.: mês 13) ficam vazias.
    """
    import pyogrio
    from pyogrio.raw import read as ler_bruto
    arquivo = str(arquivo)
    enc = {"encoding": opcoes["encoding"]} if "encoding" in opcoes else {}
    camada = opcoes.get("layer") or pyogrio.list_layers(arquivo)[0][0]
    info = pyogrio.read_info(arquivo, layer=camada, **enc)
    campos = list(info["fields"])
    datas = [c for c, t in zip(campos, info["dtypes"]) if str(t).startswith("datetime")]
    outros = [c for c in campos if c not in datas]
    meta, _, wkb, valores = ler_bruto(arquivo, layer=camada, columns=outros, **enc)
    geoms = shapely.from_wkb(wkb, on_invalid="ignore")
    gdf = gpd.GeoDataFrame(dict(zip(meta["fields"], valores)), geometry=geoms, crs=meta["crs"])
    for c in datas:
        sql = f'SELECT CAST("{c}" AS character(32)) AS v FROM "{camada}"'
        txt = pyogrio.read_dataframe(arquivo, sql=sql, read_geometry=False, **enc)["v"]
        gdf[c] = pd.to_datetime(txt.str.slice(0, 10).str.replace("/", "-"), errors="coerce",
                                format="%Y-%m-%d").values
    ruins = int(pd.isna(geoms).sum()) - int(pd.isna(pd.Series(wkb)).sum())
    log.warning("  %s: lido campo a campo (%d geometrias ilegíveis; datas impossíveis ficam vazias).",
                nome, max(ruins, 0))
    return gdf


def _ler_arquivo(arquivo, opcoes, nome):
    try:
        return gpd.read_file(arquivo, **opcoes)
    except GEOSException as erro:
        # geometria corrompida no arquivo (ex.: anel com um ponto só, nas bases do Acre)
        log.warning("  %s: geometria corrompida no arquivo (%s).", nome, erro)
        return _ler_tolerante(arquivo, opcoes, nome)
    except UnicodeDecodeError as erro:
        # Não descartar bytes silenciosamente: usar o mesmo diagnóstico UTF-8 do desktop.
        if Path(arquivo).suffix.lower() != '.shp':
            raise
        from ..dashboard.text_encoding import read_shapefile_utf8
        gdf = read_shapefile_utf8(arquivo)
        log.warning("  %s: falha de leitura (%s); conversão UTF-8 com %d campos/textos marcados para revisão.",
                    nome, erro.reason, gdf.attrs['text_encoding']['damaged_cells'])
        return gdf
    except ValueError as erro:
        # Campo de data com valor impossível no .dbf (ex.: mês 13, base do Pará)
        if "must be in" not in str(erro) and "out of range" not in str(erro):
            raise
        log.warning("  %s: data impossível no arquivo (%s).", nome, erro)
        return _ler_tolerante(arquivo, opcoes, nome)


def ler_tabela_pontos(arquivo, nome, codificacao=None, opcoes=None, limite=None):
    """Planilha (Excel/CSV) com coordenadas -> pontos em SIRGAS 2000 (ver icv/tabelas.py)."""
    opcoes = opcoes or {}
    tabela = tabelas.ler_planilha(arquivo, codificacao, opcoes.get("aba"))
    coords, cols = tabelas.coordenadas_da_tabela(tabela, opcoes.get("lat"), opcoes.get("lon"),
                                                 opcoes.get("coordenadas"))
    ambiguas = coords["ambigua"] & coords["lat"].notna()
    if ambiguas.any() and limite is not None:
        # hemisfério da latitude não informado: fica o lado que cai dentro do limite da UF
        area = union_all(limite.to_crs(SAIDA_CRS).geometry.values)
        for i in coords.index[ambiguas]:
            lat, lon = coords.at[i, "lat"], coords.at[i, "lon"]
            if not area.contains(shapely.Point(lon, lat)) and area.contains(shapely.Point(lon, -lat)):
                coords.at[i, "lat"] = -lat
    geoms = [shapely.Point(lo, la) if pd.notna(la) else None for la, lo in zip(coords["lat"], coords["lon"])]
    gdf = gpd.GeoDataFrame(tabela, geometry=geoms, crs=SAIDA_CRS)
    usadas = " / ".join(c for c in cols if c)
    log.info("  %s: planilha com %d linhas; coordenadas em '%s'; %d sem coordenada legível",
             nome, len(gdf), usadas, int(coords["lat"].isna().sum()))
    return gdf


def ler_camada(caminho, codificacao=None, camada=None, opcoes_tabela=None, limite=None):
    """Lê shapefile, KML, GeoPackage ou .zip (inclusive .zip dentro de .zip).

    `codificacao` permite forçar a leitura do texto (ex.: "latin1" ou "utf-8")
    quando a base declara uma codificação errada. `camada` escolhe o arquivo quando o
    .zip tem mais de um. Se o caminho não existir, o arquivo é procurado pelo nome
    na pasta de bases (PASTA_BASES).
    """
    if DESKTOP.get() is not None:
        return DESKTOP.get().read(str(caminho))
    arquivo, interno = localizar(caminho)
    if interno and (interno.lower().endswith(".zip") or Path(interno).suffix.lower() in tabelas.EXTENSOES_TABELA):
        # .zip guardado dentro de outro .zip (ex.: o pacote de bases enviado pelo ICV, com um
        # .zip por camada) ou planilha dentro de um .zip: copia para uma pasta temporária e lê de lá
        with tempfile.TemporaryDirectory(prefix="icv_") as tmp:
            destino = Path(tmp) / Path(interno).name
            with zipfile.ZipFile(arquivo) as z:
                destino.write_bytes(z.read(interno))
            log.info("  %s está dentro de %s", Path(interno).name, arquivo.name)
            return ler_camada(destino, codificacao, camada, opcoes_tabela, limite)
    if not interno and arquivo.suffix.lower() in tabelas.EXTENSOES_TABELA:
        gdf = ler_tabela_pontos(arquivo, arquivo.name, codificacao, opcoes_tabela, limite)
        RESUMO.setdefault("entradas", []).append(dict(arquivo=arquivo.name, registros=len(gdf)))
        return gdf
    opcoes = {}
    if codificacao:
        opcoes["encoding"] = codificacao
    if interno and interno.lower().endswith(".shp"):
        # shapefile dentro de um .zip: copia as partes para uma pasta temporária e lê de lá
        with tempfile.TemporaryDirectory(prefix="icv_") as tmp:
            gdf = _ler_arquivo(_extrair_shapefile(arquivo, interno, tmp), opcoes, Path(interno).name)
    elif interno:
        # outro arquivo dentro de um .zip (ex.: KML): lido direto, sem extrair
        gdf = _ler_arquivo(f"/vsizip/{arquivo}/{interno}", opcoes, Path(interno).name)
    elif arquivo.suffix.lower() == ".zip":
        if not camada:
            # várias camadas no .zip (ex.: o .zip de pontos com histórico do ICV traz também o de
            # polígonos): vale a que tem o mesmo nome do .zip, em vez da primeira que o GDAL achar
            with zipfile.ZipFile(arquivo) as z:
                camadas = [Path(n) for n in z.namelist() if Path(n).suffix.lower() in EXTENSOES]
            mesmo_nome = [n for n in camadas if _chave(n.stem) == _chave(arquivo.stem)]
            if len(camadas) > 1 and len(mesmo_nome) == 1:
                camada = mesmo_nome[0].stem
        try:
            gdf = _ler_arquivo(arquivo, {**opcoes, **({"layer": camada} if camada else {})}, arquivo.name)
        except Exception:
            # .zip com mais de uma camada, em subpasta ou com outro .zip dentro (bases de GO):
            # extrai numa pasta temporária, apagada logo após a leitura
            with tempfile.TemporaryDirectory(prefix="icv_") as tmp:
                alvo = _abrir_zip(arquivo, None, tmp) if not camada else None
                if camada:
                    _abrir_zip_tudo(arquivo, tmp)
                    vetores = [a for a in Path(tmp).rglob("*") if a.stem.casefold() == str(camada).casefold()
                               and a.suffix.lower() in EXTENSOES]
                    if not vetores:
                        raise ValueError(f"{arquivo.name}: camada '{camada}' não encontrada no .zip")
                    alvo = vetores[0]
                gdf = _ler_arquivo(alvo, opcoes, arquivo.name)
    else:
        if camada:
            opcoes["layer"] = camada
        gdf = _ler_arquivo(arquivo, opcoes, arquivo.name)
    gdf[gdf.geometry.name] = gdf.geometry.force_2d()  # descarta a coordenada Z (KML, IPÊ)
    if gdf.crs is None:
        raise ValueError(f"{arquivo.name}: sem sistema de coordenadas (.prj ausente).")
    nome_lido = Path(interno).name if interno else arquivo.name
    RESUMO.setdefault("entradas", []).append(dict(arquivo=nome_lido, registros=len(gdf)))
    log.info("  lido %s: %d registros (%s)", nome_lido, len(gdf), gdf.crs.to_string())
    return gdf


def ler_camadas(caminhos, codificacao=None, camada=None, opcoes_tabela=None, limite=None):
    """Lê uma ou várias camadas; várias são empilhadas como no Merge do ArcGIS.

    Usado nos estados que publicam uma base por ano (SP, AC, RR, TO). Os campos que só
    existem em algumas camadas ficam vazios nas demais.
    """
    if DESKTOP.get() is not None:
        return DESKTOP.get().read(caminhos)
    if isinstance(caminhos, (str, Path)):
        return ler_camada(caminhos, codificacao, camada, opcoes_tabela, limite)
    partes = [ler_camada(c, codificacao, camada, opcoes_tabela, limite) for c in caminhos]
    crs = partes[0].crs
    partes = [p.to_crs(crs) for p in partes]
    gdf = gpd.GeoDataFrame(pd.concat(partes, ignore_index=True), crs=crs)
    log.info("  camadas empilhadas: %d registros", len(gdf))
    return gdf


def conferir_geometria(gdf, pontos, nome):
    """Evita rodar um fluxo de pontos com uma base de polígonos (e vice-versa)."""
    tipos = set(gdf.geometry.dropna().geom_type)
    esperado = {"Point", "MultiPoint"} if pontos else {"Polygon", "MultiPolygon"}
    if tipos and not tipos & esperado:
        raise ValueError(f"{nome}: a base tem geometrias {sorted(tipos)}, mas o fluxo espera "
                         f"{'pontos' if pontos else 'polígonos'}. Confira o caminho no config.")
    outros = tipos - esperado - {"GeometryCollection"}
    if outros:
        log.warning("  %s: a base também tem geometrias %s", nome, sorted(outros))


def ler_limite(chave):
    """Lê um limite do IBGE incluído no pacote: 'BRA', 'BIOMAS' ou a sigla da UF."""
    if DESKTOP.get() is not None:
        return DESKTOP.get().boundary(chave)
    manifesto = json.loads((PASTA_LIMITES / "manifest.json").read_text(encoding="utf-8"))
    item = next((m for m in manifesto if m.get("key", m["uf"]) == chave), None)
    if item is None:
        raise ValueError(f"Limite não encontrado no pacote: {chave}")
    return gpd.read_file(PASTA_LIMITES / item["file"])


def _normal(nome):
    """Nome de campo sem acentos, espaços e símbolos (Nº_DO_PRO, N° PROCES, DESCRIÇÃ...)."""
    sem_acento = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sem_acento.casefold())


def campo(gdf, nome, obrigatorio=True):
    """Encontra a coluna sem diferenciar maiúsculas e minúsculas, como o ArcGIS.

    Se não achar o nome exato, compara sem acentos e símbolos, porque o mesmo campo
    chega com grafias diferentes conforme a codificação da base (ex.: "Nº_DO_PRO").
    """
    colunas = [c for c in gdf.columns if c != gdf.geometry.name]
    achados = [c for c in colunas if c.casefold() == nome.casefold()]
    if not achados:
        achados = [c for c in colunas if _normal(c) == _normal(nome)]
    if not achados and len(_normal(nome)) >= 5:
        # o nome do script foi cortado pelo shapefile (10 caracteres), mas a base é uma planilha
        # com o nome completo: "INTERESSAD" -> "INTERESSADO", "DATA_EMISS" -> "DATA EMISSÃO".
        # Como no shapefile, o primeiro campo com esse início é o que recebe o nome cortado.
        prefixo = [c for c in colunas if _normal(c).startswith(_normal(nome))]
        achados = prefixo[:1]
    if len(achados) == 1:
        return achados[0]
    if not obrigatorio and not achados:
        return None
    raise KeyError(f"Campo '{nome}' não encontrado (ou ambíguo) na base. Colunas: {colunas}")


# ---------------------------------------------------------------- geometria

def _make_valid_seguro(geom):
    """make_valid que não para em coleções com partes de dimensões diferentes (base de GO)."""
    try:
        return make_valid(geom)
    except GEOSException:
        if hasattr(geom, "geoms"):
            partes = [_parte_poligonal(_make_valid_seguro(g)) for g in geom.geoms]
            partes = [p for p in partes if p is not None]
            return union_all(partes) if partes else shapely.Polygon()
        return shapely.Polygon()


def _parte_poligonal(geom):
    """Do resultado de um reparo, mantém só as partes poligonais (como o RepairGeometry)."""
    if geom is None or geom.is_empty:
        return None
    if geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom
    if geom.geom_type == "GeometryCollection":
        partes = [_parte_poligonal(g) for g in geom.geoms]
        partes = [p for p in partes if p is not None]
        return union_all(partes) if partes else None
    return None


def _coordenadas_invalidas(gdf):
    """Geometrias com coordenada vazia/infinita (ex.: ponto de planilha sem lat/long) ou fora do globo."""
    xy, idx = shapely.get_coordinates(gdf.geometry.values, return_index=True)
    ruins = ~np.isfinite(xy).all(axis=1)
    if gdf.crs is not None and gdf.crs.is_geographic:
        ruins |= (np.abs(xy[:, 0]) > 180) | (np.abs(xy[:, 1]) > 90)
    mascara = np.zeros(len(gdf), dtype=bool)
    mascara[np.unique(idx[ruins])] = True
    return pd.Series(mascara, index=gdf.index)


def reparar(gdf, relatorio, nome):
    """Equivalente ao RepairGeometry: exclui geometrias nulas e corrige as inválidas."""
    if DESKTOP.get() is not None:
        return DESKTOP.get().repair(gdf, relatorio, nome)
    antes = len(gdf)
    vazias = gdf.geometry.isna() | gdf.geometry.is_empty
    _anotar(gdf, vazias, "sem geometria", nome)
    gdf = gdf[~vazias].copy()
    ruins = _coordenadas_invalidas(gdf)
    _anotar(gdf, ruins, "coordenada inválida", nome)
    gdf = gdf[~ruins].copy()
    nulas = int(vazias.sum()) + int(ruins.sum())
    invalidas = ~gdf.geometry.is_valid
    n_inv = int(invalidas.sum())
    if n_inv:
        originais = gdf.loc[invalidas].geometry.copy()
        corrigidas = originais.apply(_make_valid_seguro)
        poligonais = corrigidas.apply(_parte_poligonal)
        perdidas = poligonais.isna()
        if perdidas.any():
            detalhes = {idx: dict(motivo_invalidez=is_valid_reason(originais.loc[idx]),
                                  tipo_apos_reparo=corrigidas.loc[idx].geom_type,
                                  area_original_ha=float(originais.loc[idx].area / 10_000)
                                  if gdf.crs.is_projected else None)
                        for idx in perdidas[perdidas].index}
            mascara = gdf.index.isin(perdidas[perdidas].index)
            _anotar(gdf, mascara, "reparo não gerou polígono", nome, detalhes)
        gdf.loc[invalidas, gdf.geometry.name] = poligonais
        gdf = gdf[gdf.geometry.notna()].copy()
    sem_poligono = antes - nulas - len(gdf)
    relatorio.append(dict(etapa=f"{nome}: reparo de geometrias", sem_geometria=nulas,
                          corrigidas=n_inv, descartadas_apos_reparo=sem_poligono, restantes=len(gdf)))
    return gdf


def para_albers(gdf, relatorio, nome):
    """Reprojeta para Albers e repara de novo (a reprojeção pode invalidar geometrias)."""
    return reparar(gdf.to_crs(ALBERS), relatorio, nome + " (após reprojeção)")


# Acima deste número de recortes, o Erase é dividido entre os núcleos do processador.
RECORTES_PARA_PARALELO = 20000


def _recortar_lote(lote):
    """Recorta um lote (usado também pelos processos paralelos): [(wkb, [wkb das borrachas])]."""
    saida = []
    for wkb, wkbs_borracha in lote:
        geom = shapely.from_wkb(wkb)
        borr = shapely.from_wkb(wkbs_borracha)
        resto = geom.difference(borr[0] if len(borr) == 1 else union_all(borr))
        if geom.geom_type in ("Polygon", "MultiPolygon"):
            # o recorte pode deixar sobras de linha ou ponto na borda; ficam só as partes de área
            resto = _parte_poligonal(resto) or shapely.Polygon()
        saida.append(shapely.to_wkb(resto))
    return saida


def _processos():
    return max(1, min((os.cpu_count() or 1) - 1, 8))


def recortar(geoms, geoms_borracha, indice):
    """Para cada geometria, a diferença em relação às borrachas que a tocam (o Erase)."""
    entrada, vizinho = indice.query(geoms, predicate="intersects")  # uma consulta só, para todas
    novas = np.array(geoms, dtype=object)
    if not len(entrada):
        return list(novas)
    alvos = np.unique(entrada)
    cortes = np.split(vizinho, np.flatnonzero(np.diff(entrada)) + 1)
    n_proc = _processos()
    if len(alvos) >= RECORTES_PARA_PARALELO and n_proc > 1:
        try:
            wkb_alvo = shapely.to_wkb(novas[alvos])
            wkb_borr = shapely.to_wkb(geoms_borracha)
            tarefas = [(wkb_alvo[k], [wkb_borr[v] for v in viz]) for k, viz in enumerate(cortes)]
            tamanho = max(1000, len(tarefas) // (n_proc * 8))
            lotes = [tarefas[k:k + tamanho] for k in range(0, len(tarefas), tamanho)]
            from concurrent.futures import ProcessPoolExecutor
            log.info("  recorte de %d geometrias em %d processos paralelos", len(alvos), n_proc)
            with ProcessPoolExecutor(max_workers=n_proc) as pool:
                resultado = [w for parte in pool.map(_recortar_lote, lotes) for w in parte]
            novas[alvos] = shapely.from_wkb(resultado)
            return list(novas)
        except Exception as erro:  # sem processos paralelos (ex.: ambiente restrito): segue em série
            log.warning("  recorte em paralelo não foi possível (%s); seguindo em série.", erro)
    for i, viz in zip(alvos, cortes):
        geom = novas[i]
        borr = geoms_borracha[viz]
        resto = geom.difference(borr[0] if len(borr) == 1 else union_all(borr))
        if geom.geom_type in ("Polygon", "MultiPolygon"):
            resto = _parte_poligonal(resto) or shapely.Polygon()
        novas[i] = resto
    return list(novas)


def subtrair(gdf, borracha, relatorio, nome, motivo="totalmente desembargado", *, tolerancia_m=0.0):
    """Equivalente ao Erase: recorta de cada polígono as áreas cobertas por `borracha`.

    Polígonos totalmente cobertos são removidos. O recorte é só geométrico,
    sem comparar processos, como no script original.
    """
    if borracha is None or borracha.empty:
        return gdf
    borracha = borracha[borracha.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
    novas = recortar(gdf.geometry.values, borracha.geometry.values, borracha.sindex)
    if tolerancia_m:
        # Somente para o retorno de coordenadas da prévia local.
        for i, geom in enumerate(gdf.geometry):
            if not novas[i].is_empty and any(
                geom.equals_exact(borracha.geometry.iloc[j], tolerancia_m, normalize=True)
                for j in borracha.sindex.query(geom, predicate="intersects")
            ):
                novas[i] = shapely.Polygon()
    gdf = gdf.copy()
    gdf[gdf.geometry.name] = gpd.GeoSeries(novas, index=gdf.index, crs=gdf.crs)
    vazios = gdf.geometry.is_empty
    _anotar(gdf, vazios, motivo, nome)
    relatorio.append(dict(etapa=f"{nome}: subtração ({motivo})",
                          removidos=int(vazios.sum()), restantes=int((~vazios).sum())))
    return gdf[~vazios].copy()


def dentro_do_limite(gdf, limite, relatorio, nome):
    """Equivalente ao SelectLayerByLocation (INTERSECT): mantém, sem recortar, o que toca o limite."""
    area = union_all(limite.to_crs(gdf.crs).geometry.values)
    prepare(area)  # acelera o teste de interseção em bases grandes
    dentro = gdf.intersects(area)
    _anotar(gdf, ~dentro, "fora do limite", nome)
    relatorio.append(dict(etapa=f"{nome}: recorte pelo limite", fora_do_limite=int((~dentro).sum()),
                          restantes=int(dentro.sum())))
    return gdf[dentro].copy()


def buffer_pontos(gdf, raio_m, relatorio, nome):
    """Equivalente ao Buffer de pontos (raio em metros, calculado em Albers)."""
    gdf = gdf.to_crs(ALBERS).copy()
    gdf[gdf.geometry.name] = gdf.geometry.buffer(raio_m)
    relatorio.append(dict(etapa=f"{nome}: buffer de {raio_m} m", restantes=len(gdf)))
    return gdf


def area_ha(gdf):
    """Área em hectares, sempre calculada em Albers."""
    return gdf.geometry.to_crs(ALBERS).area / 10_000


# ---------------------------------------------------------------- saída

def salvar_shapefile(gdf, pasta, nome, relatorio):
    """Grava o shapefile final em SIRGAS 2000 (UTF-8), recalculando a área em Albers."""
    if DESKTOP.get() is not None:
        return DESKTOP.get().output(gdf, nome)
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    gdf = gdf.reset_index(drop=True)
    saida = gdf.to_crs(SAIDA_CRS)
    caminho = pasta / f"{nome}.shp"
    if caminho.exists():
        for parte in pasta.glob(f"{nome}.*"):
            if parte.suffix.lower() != ".gpkg":
                parte.unlink()
    if saida.empty:
        log.warning("  %s: nenhum registro; arquivo não gravado.", nome)
        relatorio.append(dict(etapa=f"gravação {nome}", registros=0))
        return None
    tipos = saida.geometry.geom_type
    if tipos.isin(["Polygon", "MultiPolygon"]).any() and not tipos.isin(["Polygon", "MultiPolygon"]).all():
        # shapefile de polígonos não aceita linha nem ponto: das coleções ficam só as partes de área
        saida = saida.copy()
        saida[saida.geometry.name] = saida.geometry.apply(_parte_poligonal)
        sem_area = saida.geometry.isna()
        if sem_area.any():
            log.warning("  %s: %d registro(s) sem parte de área (sobra de linha/ponto) não gravados.",
                        nome, int(sem_area.sum()))
            saida = saida[~sem_area]
    # A transformação final pode criar auto-interseções por arredondamento.
    invalidas = ~saida.geometry.is_valid
    if invalidas.any():
        corrigidas = saida.geometry.loc[invalidas].apply(_make_valid_seguro).apply(_parte_poligonal)
        sem_area = corrigidas.isna() | corrigidas.is_empty
        if not corrigidas[~sem_area].is_valid.all():
            raise ValueError(f"{nome}: geometria inválida na saída EPSG:4674. Revise a base.")
        saida = saida.copy()
        saida.loc[invalidas, saida.geometry.name] = corrigidas
        if sem_area.any():
            perdidas = corrigidas.index[sem_area]
            if pasta.name != "mapbiomas":
                motivo = "sem parte poligonal após reprojeção final"
                separadas = gdf.loc[perdidas].copy()
                separadas["motivo"] = motivo
                separadas["etapa"] = "saída EPSG:4674"
                logs = pasta / "logs"
                logs.mkdir(exist_ok=True)
                separadas.to_file(logs / f"revisar_{nome}.gpkg", driver="GPKG", index=False)
                contagens = RESUMO.setdefault("descartes", {})
                contagens[motivo] = contagens.get(motivo, 0) + len(perdidas)
                log.warning("%s: %d registros separados em logs/revisar_%s.gpkg", nome, len(perdidas), nome)
            saida = saida.drop(index=perdidas)
            if saida.empty:
                raise ValueError("Nenhuma geometria poligonal válida após reprojeção.")
        if pasta.name != "mapbiomas":
            log.warning("%s: %d reparos na reprojeção final EPSG:4674.", nome, invalidas.sum()-sem_area.sum())
            relatorio.append(dict(etapa="reparo final EPSG:4674", corrigidas=int(invalidas.sum()-sem_area.sum()),
                                  separados=int(sem_area.sum()),
                                  registros=len(saida)))
    # shapefile aceita nomes de campo com até 10 caracteres
    saida.rename(columns={"source_action": "source_act"}).to_file(
        caminho, driver="ESRI Shapefile", encoding="utf-8", index=False)
    relatorio.append(dict(etapa=f"gravação {nome}.shp", registros=len(saida)))
    if pasta.name != "mapbiomas":
        col_area = next((c for c in ("embarg_are", "asv_area", "aif_area") if c in saida.columns), None)
        RESUMO.setdefault("saidas", []).append(dict(
            arquivo=f"{nome}.shp", registros=len(saida),
            area_ha=float(saida[col_area].sum()) if col_area else None))
    log.info("  gravado %s (%d registros)", caminho, len(saida))
    if GERAR_GEOPACKAGE:
        _salvar_geopackage(saida, pasta / f"{nome}.gpkg")
    return caminho


# Gera também uma cópia de cada base final em GeoPackage ([geral] gerar_geopackage).
GERAR_GEOPACKAGE = True


def ler_saida(shp):
    """Lê uma saída já gravada por um fluxo ou consolidação, de preferência pelo GeoPackage.

    O GeoPackage tem o mesmo conteúdo do shapefile, sem o limite de 254 caracteres nos textos
    e de 2 GB no arquivo, e é lido mais depressa. Se ele não existir ou for mais antigo que o
    shapefile (ex.: estava aberto no QGIS e não foi atualizado), vale o shapefile.
    """
    shp = Path(shp)
    gpkg = shp.with_suffix(".gpkg")
    if gpkg.exists() and (not shp.exists() or gpkg.stat().st_mtime >= shp.stat().st_mtime - 1):
        gdf = ler_camada(gpkg)
        return gdf.rename(columns={"source_action": "source_act"})
    return ler_camada(shp)


def _salvar_geopackage(saida, caminho):
    """Cópia em GeoPackage, com o mesmo conteúdo do shapefile (camada com o nome do arquivo)."""
    if caminho.exists():
        try:
            caminho.unlink()
        except PermissionError:
            log.warning("  %s está aberto em outro programa; GeoPackage não atualizado.", caminho.name)
            return
    saida.to_file(caminho, driver="GPKG", layer=caminho.stem, index=False)


def juntar(partes):
    """Equivalente ao Merge: empilha camadas com os mesmos campos."""
    partes = [p for p in partes if p is not None and len(p)]
    if not partes:
        return None
    return gpd.GeoDataFrame(pd.concat(partes, ignore_index=True), crs=partes[0].crs)
