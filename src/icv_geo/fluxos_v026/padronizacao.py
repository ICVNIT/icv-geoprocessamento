"""Padronização dos nomes das bases: arquivos novos em bases\\<UF> passam a ter o nome do config.

Os órgãos às vezes mudam o nome do arquivo de um mês para o outro. Em vez de renomear à mão,
basta colocar o arquivo novo na pasta do estado (bases\\<UF>). Antes de rodar, o programa olha
os arquivos da pasta que não têm nenhum dos nomes do config e reconhece cada um pelo conteúdo:

  1. tipo de geometria (polígono, ponto ou planilha com coordenadas);
  2. campos que o fluxo lê daquela base (processo, descrição, datas etc.);
  3. se ainda sobrar mais de uma possibilidade (ex.: embargos e desembargos com os mesmos
     campos), a palavra "desembargo" no nome e a semelhança com o nome padrão.

Reconhecido com segurança, o arquivo recebe o nome padrão (o que está no config). O arquivo
antigo com esse nome, se houver, vai para bases\\<UF>\\_anteriores (nada é apagado). O que não
puder ser decidido com segurança fica como está e aparece no log e na tabela
padronizacao_*.csv da pasta de logs, para conferência.

Nomes com data dentro (ex.: "... 01_01_2018 a 30_07_2026 ...") também podem ser escritos no
config com asterisco ('bases\\ES\\Relatório de fiscalizações*polígono*.shp'); nesse caso vale o
arquivo mais recente que combinar e nada é renomeado.
"""
import csv
import logging
import os
import shutil
import tempfile
import zipfile
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path, PureWindowsPath

import pyogrio

from . import comum, tabelas

log = logging.getLogger("icv")

SIDECARS = (".shp", ".shx", ".dbf", ".prj", ".cpg", ".sbn", ".sbx", ".qix", ".shp.xml", ".qmd")
PASTA_ANTERIORES = "_anteriores"


def _caminho(valor):
    texto = str(valor)
    if "\\" in texto and os.name != "nt":
        return Path(PureWindowsPath(texto).as_posix())
    return Path(texto)


def _campos_do_ramo(r):
    """Campos que o fluxo lê da base principal (só os nomes simples; funções e alternativas não entram)."""
    campos = []
    for chave in ("processo", "cod", "detentor", "cpf"):
        if isinstance(r.get(chave), str):
            campos.append(r[chave])
    campos += [d for d in r.get("descricao", []) if isinstance(d, str)]
    for origem, _regra in (r.get("datas") or {}).values():
        campos += [origem] if isinstance(origem, str) else [o for o in origem if isinstance(o, str)]
    return list(dict.fromkeys(campos))


def entradas(config, fluxos):
    """Uma linha por base do config: fluxo, papel, pasta, nomes padrão, campos e tipo esperados.

    Entram todos os fluxos do config (não só os que vão rodar), para um arquivo de outro fluxo
    não ser confundido com uma base do fluxo que está rodando.
    """
    linhas = []
    for nome in config:
        if nome not in fluxos:
            continue
        for r in fluxos[nome]["ramos"]:
            for papel, campos in ((r["entrada"], _campos_do_ramo(r)), (r["apagar"], [])):
                if not papel or not config[nome].get(papel):
                    continue
                valor = config[nome][papel]
                caminhos = [_caminho(v) for v in (valor if isinstance(valor, list) else [valor])]
                linhas.append(dict(fluxo=nome, papel=papel, pasta=caminhos[0].parent,
                                   nomes=[c.name for c in caminhos], campos=campos,
                                   pontos=bool(r["pontos"]), desembargo=papel == r["apagar"]))
    return linhas


def _itens_da_pasta(pasta):
    """Arquivos de dados soltos na pasta (um item por shapefile, sem os arquivos auxiliares)."""
    if not pasta.is_dir():
        return []
    itens = []
    for arq in sorted(pasta.iterdir()):
        if not arq.is_file():
            continue
        ext = arq.suffix.lower()
        if ext == ".zip" or ext in comum.EXTENSOES:
            itens.append(arq)
    return itens


def _ler_amostra(caminho):
    """Colunas e tipos de geometria de uma camada, lendo só o começo dela."""
    for enc in (None, "latin1"):
        try:
            gdf = pyogrio.read_dataframe(str(caminho), max_features=200, **({"encoding": enc} if enc else {}))
            tipos = set(gdf.geometry.dropna().geom_type) if gdf.geometry is not None else set()
            return [c for c in gdf.columns if c != "geometry"], tipos
        except UnicodeDecodeError:
            continue
    return None


def _esquema(arquivo, pasta_tmp):
    """(tipo, colunas, camada) do arquivo: tipo é 'poligono', 'ponto' ou 'tabela'; None se não der."""
    ext = arquivo.suffix.lower()
    try:
        if ext in tabelas.EXTENSOES_TABELA:
            tabela = tabelas.ler_planilha(arquivo)
            tabelas.colunas_coordenadas(tabela)  # sem colunas de coordenadas não é base de pontos
            return "tabela", list(tabela.columns), arquivo
        camada = arquivo
        if ext == ".zip":
            destino = Path(pasta_tmp) / arquivo.stem
            comum._abrir_zip_tudo(arquivo, destino)
            vetores = [a for a in destino.rglob("*") if a.suffix.lower() in comum.EXTENSOES]
            if len(vetores) > 1:
                mesmo = [a for a in vetores if comum._chave(a.stem) == comum._chave(arquivo.stem)]
                vetores = mesmo
            if len(vetores) != 1:
                return None
            camada = vetores[0]
            if camada.suffix.lower() in tabelas.EXTENSOES_TABELA:
                tipo, colunas, _ = _esquema(camada, pasta_tmp)
                return tipo, colunas, camada
        amostra = _ler_amostra(camada)
        if amostra is None:
            return None
        colunas, tipos = amostra
        if tipos & {"Point", "MultiPoint"}:
            return "ponto", colunas, camada
        if tipos & {"Polygon", "MultiPolygon"}:
            return "poligono", colunas, camada
    except Exception as erro:  # arquivo corrompido, formato desconhecido etc.
        log.info("  padronização: não deu para ler %s (%s)", arquivo.name, erro)
    return None


def _tem_campo(colunas, nome):
    normais = [comum._normal(c) for c in colunas]
    alvo = comum._normal(nome)
    if any(c.casefold() == nome.casefold() for c in colunas) or alvo in normais:
        return True
    return len(alvo) >= 5 and any(c.startswith(alvo) for c in normais)


def _semelhanca(a, b):
    def limpo(n):
        return "".join(ch for ch in comum._normal(Path(n).stem) if not ch.isdigit())
    return SequenceMatcher(None, limpo(a), limpo(b)).ratio()


def _escolher(arquivo, tipo, colunas, candidatas):
    """Devolve (entrada, None) quando a escolha é segura, ou (None, motivo)."""
    compat = [e for e in candidatas
              if (tipo in ("ponto", "tabela") if e["pontos"] else tipo == "poligono")
              and all(_tem_campo(colunas, c) for c in e["campos"])]
    if not compat:
        return None, "não combina com nenhuma base do estado (tipo de geometria ou campos)"
    havia_varias = len(compat) > 1
    # embargos x desembargos: a palavra no nome decide quando os campos não decidem
    desemb = "desemb" in comum._normal(arquivo.name)
    filtradas = [e for e in compat if e["desembargo"] == desemb]
    compat = filtradas or compat
    if len(compat) > 1:
        notas = sorted(((max(_semelhanca(arquivo.name, n) for n in e["nomes"]), i) for i, e in enumerate(compat)),
                       reverse=True)
        (melhor, i1), (segunda, _) = notas[0], notas[1]
        if melhor < 0.6 or melhor - segunda < 0.1:
            opcoes = ", ".join(f"{e['fluxo']}/{e['papel']}" for e in compat)
            return None, f"pode ser mais de uma base ({opcoes})"
        compat = [compat[i1]]
    entrada = compat[0]
    if havia_varias and max(_semelhanca(arquivo.name, n) for n in entrada["nomes"]) < 0.5:
        return None, (f"combina com mais de uma base; a mais provável é {entrada['fluxo']}/{entrada['papel']}, "
                      "mas o nome é muito diferente para ter certeza")
    if len(entrada["nomes"]) > 1:
        return None, (f"parece ser da série por ano de {entrada['fluxo']} ({', '.join(entrada['nomes'])}); "
                      "se for um ano novo, acrescente o nome no config")
    return entrada, None


def _partes_shp(shp):
    return [p for p in shp.parent.iterdir()
            if p.is_file() and comum._chave(p.name).startswith(comum._chave(shp.stem) + ".")
            and p.name[len(shp.stem):].lower() in SIDECARS]


def _guardar_anterior(alvo, carimbo):
    """Move o arquivo com o nome padrão (e as partes do shapefile) para _anteriores."""
    partes = _partes_shp(alvo) if alvo.suffix.lower() == ".shp" else [alvo]
    partes = [p for p in partes if p.exists()]
    if not partes:
        return
    destino = alvo.parent / PASTA_ANTERIORES
    destino.mkdir(exist_ok=True)
    stamp = carimbo
    n = 0
    while any((destino / f"{alvo.stem}_{carimbo}{p.name[len(alvo.stem):]}").exists() for p in partes):
        n += 1
        carimbo = f"{stamp}_{n}"
    for p in partes:
        sufixo = p.name[len(alvo.stem):]
        shutil.move(str(p), str(destino / f"{alvo.stem}_{carimbo}{sufixo}"))


def _aplicar(arquivo, camada, alvo, carimbo):
    """Dá ao arquivo novo o nome padrão. Devolve a descrição do que foi feito."""
    ext_novo, ext_alvo = arquivo.suffix.lower(), alvo.suffix.lower()
    if ext_novo == ext_alvo:
        _guardar_anterior(alvo, carimbo)
        if ext_novo == ".shp":
            for p in _partes_shp(arquivo):
                p.rename(alvo.with_name(alvo.stem + p.name[len(arquivo.stem):]))
        else:
            arquivo.rename(alvo)
        return "renomeado"
    if ext_novo == ".zip" and ext_alvo == ".shp" and camada.suffix.lower() == ".shp":
        _guardar_anterior(alvo, carimbo)
        for p in _partes_shp(camada):
            shutil.copyfile(p, alvo.with_name(alvo.stem + p.name[len(camada.stem):]))
        _guardar_anterior(arquivo, carimbo)
        return "extraído do .zip"
    if ext_novo == ".shp" and ext_alvo == ".zip":
        _guardar_anterior(alvo, carimbo)
        with zipfile.ZipFile(alvo, "w", zipfile.ZIP_DEFLATED) as z:
            for p in _partes_shp(arquivo):
                z.write(p, alvo.stem + p.name[len(arquivo.stem):])
        _guardar_anterior(arquivo, carimbo)
        return "compactado em .zip"
    return None


def padronizar(config, fluxos, pasta_logs=None, aplicar=True):
    """Reconhece e renomeia os arquivos novos das pastas dos estados. Devolve as linhas do relatório."""
    todas = entradas(config, fluxos)
    por_pasta = {}
    for e in todas:
        por_pasta.setdefault(e["pasta"], []).append(e)
    carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
    linhas = []
    for pasta, candidatas in sorted(por_pasta.items()):
        padrao = {comum._chave(n) for e in candidatas for n in e["nomes"]}
        padrao_stems = {comum._chave(Path(n).stem) for n in padrao}
        novos = [a for a in _itens_da_pasta(pasta)
                 if comum._chave(a.name) not in padrao and comum._chave(a.stem) not in padrao_stems
                 and not any("*" in n and comum.combina(a.name, n) for e in candidatas for n in e["nomes"])]
        if not novos:
            continue
        escolhas = {}
        with tempfile.TemporaryDirectory(prefix="icv_pad_") as tmp:
            for arq in novos:
                esquema = _esquema(arq, tmp)
                if esquema is None:
                    linhas.append(dict(pasta=pasta.name, arquivo=arq.name, situacao="não reconhecido",
                                       nome_padrao="", fluxo="", motivo="não foi possível ler a camada"))
                    continue
                tipo, colunas, camada = esquema
                entrada, motivo = _escolher(arq, tipo, colunas, candidatas)
                if entrada is None:
                    linhas.append(dict(pasta=pasta.name, arquivo=arq.name, situacao="não reconhecido",
                                       nome_padrao="", fluxo="", motivo=motivo))
                    continue
                escolhas.setdefault(id(entrada), []).append((arq, camada, entrada))
            for lista in escolhas.values():
                if len(lista) > 1:
                    for arq, _, entrada in lista:
                        linhas.append(dict(pasta=pasta.name, arquivo=arq.name, situacao="não reconhecido",
                                           nome_padrao=entrada["nomes"][0], fluxo=entrada["fluxo"],
                                           motivo="mais de um arquivo novo para a mesma base"))
                    continue
                arq, camada, entrada = lista[0]
                alvo = pasta / entrada["nomes"][0]
                acao = _aplicar(arq, camada, alvo, carimbo) if aplicar else "reconhecido (sem renomear)"
                linhas.append(dict(pasta=pasta.name, arquivo=arq.name,
                                   situacao=acao or "não reconhecido", nome_padrao=alvo.name,
                                   fluxo=f"{entrada['fluxo']}/{entrada['papel']}",
                                   motivo="" if acao else "formato diferente do nome padrão "
                                                          f"({arq.suffix} x {alvo.suffix})"))
    for linha in linhas:
        if linha["situacao"] == "não reconhecido":
            log.warning("  padronização: %s\\%s não reconhecido — %s", linha["pasta"], linha["arquivo"], linha["motivo"])
        else:
            log.info("  padronização: %s\\%s → %s (%s, %s)", linha["pasta"], linha["arquivo"], linha["nome_padrao"],
                     linha["situacao"], linha["fluxo"])
    if linhas:
        comum._INDICE = None  # os nomes mudaram: refaz o índice das bases
        if pasta_logs:
            Path(pasta_logs).mkdir(parents=True, exist_ok=True)
            caminho = Path(pasta_logs) / f"padronizacao_{carimbo}.csv"
            with open(caminho, "w", newline="", encoding="utf-8-sig") as arq:
                w = csv.DictWriter(arq, fieldnames=["pasta", "arquivo", "situacao", "nome_padrao", "fluxo", "motivo"],
                                   delimiter=";")
                w.writeheader()
                w.writerows(linhas)
            log.info("  tabela da padronização: %s", caminho)
    return linhas
