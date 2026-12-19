"""Fluxos de embargos e ASVs: tradução dos scripts do ModelBuilder.

Cada fluxo é descrito em FLUXOS (abaixo) e executado por `executar_fluxo()`, que segue
a mesma ordem dos modelos:

    1. leitura da base (várias camadas são empilhadas, como no Merge; no Piauí,
       os atributos são extraídos do KML)
    2. reparo de geometrias (RepairGeometry)
    3. reprojeção para Albers
    4. buffer de 60 m, nas bases de pontos
    5. subtração dos desembargos (Erase), quando houver
    6. seleção pelo limite estadual ou nacional (SelectLayerByLocation)
    7. padronização dos campos (AddField + CalculateField + DeleteField)
    8. filtros (SelectLayerByAttribute), quando houver
    9. gravação em shapefile, SIRGAS 2000, com área em hectares calculada em Albers

As regras da primeira leva (federais, ES, GO, MT, PI, MG) foram transcritas pelo Gabriel
e conferidas com o ICV. As dos demais estados foram transcritas dos scripts recebidos
em 18/11/2026 (All_Scripts_Bases).
"""

import json
import logging
import re
import unicodedata
from datetime import date
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from . import comum
from .autos import build_flows, CAMPOS_AUTOS, filtro as filtro_autos
from .datas import converter, texto
from .kml_pi import extrair_kml_pi

log = logging.getLogger("icv")

CAMPOS_EMBARGOS = ["detentor", "cpf_cnpj_d", "source", "uf", "source_cod", "src_cd_pro", "descriptio",
                   "embargo_dt", "charged_at", "dat_d_base", "transparen", "embarg_are", "jurisdicti"]
CAMPOS_ASVS = ["detentor", "cpf_cnpj_d", "source", "uf", "source_cod", "src_cd_pro", "descriptio",
               "author_dat", "expira_dat", "dat_d_base", "transparen", "asv_area", "jurisdicti"]
CAMPOS_PESSOAIS = ["detentor", "cpf_cnpj_d"]
INCLUIR_SOURCE_ACTION = False
TAMANHO_TEXTO = 250    # tamanho dos campos de texto longos no ModelBuilder (detentor, descriptio)
TAMANHOS = {"detentor": 250, "cpf_cnpj_d": 150, "source": 50, "uf": 50, "source_cod": 150, "src_cd_pro": 100,
            "descriptio": 250, "embargo_dt": 100, "charged_at": 100, "author_dat": 100, "expira_dat": 100,
            "dat_d_base": 50, "transparen": 50, "buff_raio": 50, "jurisdicti": 50}
RAIO_PONTOS = 60       # buffer das bases de pontos, em metros ("60 Meters" nos scripts)

REGRAS_FEDERAIS = json.loads((Path(__file__).with_name("regras_federais.json")).read_text(encoding="utf-8"))


class Alt(tuple):
    """Nomes alternativos do mesmo campo: usa o primeiro que existir e estiver preenchido.

    Ex.: no Acre, a base de 2026 traz "N° PROCES" e as anteriores "N_PROCESSO".
    """
    def __new__(cls, *nomes):
        return super().__new__(cls, nomes)


def ramo(entrada, processo, descricao=(), detentor=None, cpf=None, datas=None, prefixo="",
         separador="", apagar=None, kml=None, source=None, cod=None, sep_desc=" - ", id_objectid=False,
         pontos=False, uf=None, transparencia="Ativa", acao=None, opcional=False):
    """Uma base de entrada dentro de um fluxo (ex.: SEMA e SIGA em Mato Grosso).

    processo / cod / descricao / detentor / cpf: nome do campo, Alt(...) ou função(gdf).
    cod: o que vem depois do número do registro no source_cod (padrão: o processo).
    id_objectid: o script usa OBJECTID (começa em 1) em vez de FID (começa em 0).
    datas: {campo_destino: (campo_origem ou [campos], regra de datas.py)}.
    acao: órgão de origem gravado no source_action, quando é diferente da sigla do source.
    opcional: a base só é processada se o seu caminho estiver no config.
    """
    return dict(entrada=entrada, processo=processo, descricao=list(descricao), detentor=detentor, cpf=cpf,
                datas=datas or {}, prefixo=prefixo, separador=separador, apagar=apagar, kml=kml, source=source,
                cod=cod, sep_desc=sep_desc, id_objectid=id_objectid, pontos=pontos, uf=uf,
                transparencia=transparencia, acao=acao, opcional=opcional)


# ---------------------------------------------------------------- funções de campos especiais

def _txt(gdf, nome):
    col = comum.campo(gdf, nome, obrigatorio=False)
    if col is None:
        return pd.Series("", index=gdf.index)
    return gdf[col].map(texto)


def so_numeros(nome):
    """Mantém só os dígitos (so_numeros() dos scripts de Goiás)."""
    return lambda g: _txt(g, nome).str.replace(r"[^0-9]", "", regex=True)


def concatenar(*nomes, sep=""):
    return lambda g: _txt(g, nomes[0]).str.cat([_txt(g, n) for n in nomes[1:]], sep=sep)


def _pa_cod(sem_car, com_car):
    """Arcade do Pará: acrescenta "-P_SemCAR" e "-P_ComCAR" quando preenchidos."""
    def f(g):
        s1, s2 = _txt(g, sem_car), _txt(g, com_car)
        return s1.map(lambda v: f"-{v}" if v else "") + s2.map(lambda v: f"-{v}" if v else "")
    return f


def _ro_limpa_cod(v):
    return re.sub(r"[-_]+", "", v)


def _ro_alnum(v):
    return re.sub(r"[^0-9A-Za-z]", "", v)


def _ro_juntar(a, b):
    return f"{a}-{b}" if a and b else (a or b)


def _ro_desc(v):
    v = _ro_alnum(v)
    return "" if re.fullmatch(r"[Xx]+", v) or v == "1" else v


def ro_cod(g):
    """monta(FID, id, num_embarg) do script 16 - Rondônia."""
    return _txt(g, "id").map(_ro_limpa_cod) + _txt(g, "num_embarg").map(_ro_limpa_cod)


def ro_processo(g):
    return pd.Series([_ro_juntar(_ro_alnum(a), _ro_alnum(b))
                      for a, b in zip(_txt(g, "id"), _txt(g, "num_embarg"))], index=g.index)


def ro_descricao(g):
    return pd.Series([_ro_juntar(_ro_desc(a), _ro_desc(b))
                      for a, b in zip(_txt(g, "enqua_boa"), _txt(g, "embargo_ti"))], index=g.index)


def rr_ibama_processo(g):
    """GeraCodigo / GeraID do script 17 - Roraima IBAMA: processo ou, sem ele, o número do TAD."""
    proc, tad = _txt(g, "num_proces"), _txt(g, "num_tad")
    return proc.where(proc.str.strip() != "", tad)


# --------------------------------------------------------------------------------------
# Catálogo dos fluxos. "script" é o nome do modelo original do ICV.
# Campos não citados num ramo ficam em branco (" "), como nos scripts.
# --------------------------------------------------------------------------------------
FLUXOS = {
    # ============================ federais ============================
    "br_ibama_embargos": dict(
        script="01 - BR IBAMA_embargo_Pamgia.py", tema="embargos", uf="BR", limite="BRA",
        saida="br_ibama_embargos", ramos=[ramo(
            "base", source="IBAMA/BR", processo="num_proces", descricao=["des_tad"], detentor="nome_embar",
            cpf="cpf_cnpj_e", prefixo="-emb-", datas={"embargo_dt": ("dat_embarg", "federal_embargo")})]),
    "br_icmbio_embargos": dict(
        script="01 - BR ICMBio_embargo.py", tema="embargos", uf="BR", limite="BRA",
        saida="br_icmbio_embargos", ramos=[ramo(
            "base", source="ICMBio/BR", processo="processo", descricao=["desc_infra"], detentor="autuado",
            cpf="cpf_cnpj", prefixo="-emb-", datas={"embargo_dt": ("data", "federal_embargo")})]),
    "br_asvs": dict(
        script="01 - IBAMA_ASV_Pamgia.py + 00 - BRASIL ASV (Filtrada) + 00 - BRASIL ASV (Bases não aproveitadas)",
        tema="asvs", uf="BR", limite="BRA", saida="br_asvs", filtro="federal_asv", ramos=[ramo(
            "base", source="IBAMA/BR", processo="nu_autoriz", descricao=["tipo_ativi"], detentor="nm_detento",
            cpf="nu_cpf_cnp", prefixo="-asv-",
            datas={"author_dat": ("dt_valid_i", "federal_asv"), "expira_dat": ("dt_valid_f", "federal_asv")})]),

    # ============================ ASVs – polígonos ============================
    "ac_asvs": dict(
        script="ASVs/Poligonos/02 - Acre.py", tema="asvs", uf="AC", limite="AC", saida="ac_asvs", ramos=[ramo(
            "base", source="IMAC/AC", processo="nu_autoriz", descricao=["tipo_ativi"], detentor="nm_detento",
            cpf="nu_cpf_cnp", prefixo="ac-asv-", separador="-",
            datas={"author_dat": ("dt_valid_i", "federal_asv"), "expira_dat": ("dt_valid_f", "federal_asv")})]),
    "ba_asvs": dict(
        script="ASVs/Poligonos/04 - Bahia (transp. ativa pol).py", tema="asvs", uf="BA", limite="BA",
        saida="ba_asvs", ramos=[ramo(
            "base", source="INEMA/BA", processo="processo", descricao=["objetivo"], prefixo="ba-asv-",
            separador="-", datas={"author_dat": ("dtportaria", "iso_estrito")})]),
    "go_asvs_ipe": dict(
        script="ASVs/Poligonos/07 - Goiás (tranps. ativa sga ipê - poligono_ASV).py", tema="asvs", uf="GO",
        limite="GO", saida="go_asvs_ipe", ramos=[ramo(
            "base", source="SEMAD/GO", processo=so_numeros("codigosoli"), descricao=["tipolicenc", "descricaoa"],
            prefixo="go-asv-", separador="-",
            datas={"author_dat": ("dataemissa", "data"), "expira_dat": ("datavalida", "data")})]),
    "go_asvs_sga": dict(
        script="ASVs/Poligonos/07 - Goiás (transp. ativa sga - poligono_ASV).py", tema="asvs", uf="GO",
        limite="GO", saida="go_asvs_sga", filtro="go_sga", ramos=[ramo(
            "base", source="SEMAD/GO", processo="numero_lic", descricao=["nome_tipo"], prefixo="go-asv-",
            separador="-", datas={"author_dat": ("dt_abertur", "go_sga"), "expira_dat": ("dt_valida0", "texto")})]),
    "mg_asvs_ief": dict(
        script="ASVs/Poligonos/06 - Minas Gerais (transp. ativa pol_a).py", tema="asvs", uf="MG", limite="MG",
        saida="mg_asvs_ief", ramos=[ramo(
            "base", source="IEF/MG", processo="n_processo", descricao=["modalidade"], prefixo="mg-asv-",
            separador="-", datas={"author_dat": ("data_publi", "mg_ief")})]),
    "mg_asvs_feam": dict(
        script="ASVs/Poligonos/06 - Minas Gerais (transp. ativa pol_b / pol_c).py", tema="asvs", uf="MG",
        limite="MG", saida="mg_asvs_feam", ramos=[ramo(
            "base", source="IEF/MG", processo="n_proc_lic", descricao=["modalidade"], prefixo="mg-asv-",
            separador="-", datas={"author_dat": ("n_proc_lic", "mg_ano")})]),
    "ms_asvs": dict(
        script="ASVs/Poligonos/16 - Mato Grosso do Sul.py", tema="asvs", uf="MS", limite="MS", saida="ms_asvs",
        filtro="ms_asv", ramos=[ramo(
            "base", source="IMASUL/MS", processo="num_autori", descricao=["tipo_empre", "STATUS_LIC"],
            detentor="nome_deten", cpf="CNPJ", prefixo="ms-asv-", separador="-", id_objectid=True,
            datas={"author_dat": ("data_exped", "flex_1900"), "expira_dat": ("data_valid", "flex_1900")})]),
    "mt_asvs": dict(
        script="ASVs/Poligonos/08 - Mato Grosso (transp. ativa pol_ASV - filtradas / nao utilizadas).py",
        tema="asvs", uf="MT", limite="MT", saida="mt_asvs", filtro="mt_asv", ramos=[ramo(
            "base", source="SEMA/MT", processo="PROCESSO", descricao=["MODELO", "OBJETIVO"], detentor="EMPREENDIM",
            cpf="CPF_CNPJ", prefixo="mt-asv-", separador="-",
            datas={"author_dat": ("ATIVACAO", "mt_autorizacao"), "expira_dat": ("VENCIMENTO", "mt_vencimento")})]),
    "pa_asvs": dict(
        script="ASVs/Poligonos/09 - Pará.py", tema="asvs", uf="PA", limite="PA", saida="pa_asvs", ramos=[ramo(
            "base", source="SEMAS/PA", processo="PROCESSO", descricao=["car"], prefixo="pa-asv-",
            datas={"expira_dat": ("VALIDAUAS", "data_ou_br")})]),
    "pb_asvs": dict(
        script="ASVs/Poligonos/12 - Paraíba (transp. ativa pol_b).py", tema="asvs", uf="PB", limite="PB",
        saida="pb_asvs", ramos=[ramo(
            "base", source="SUDEMA/PB", processo="Autorizaca", descricao=["area_m2"],
            prefixo="pb-asv-", separador="-")]),
    "pi_asvs": dict(
        script="ASVs_PI_*_KML_atualizado.R + 11 - Piauí_ASV.py", tema="asvs", uf="PI", limite="PI", saida="pi_asvs",
        ramos=[ramo(nome, source="SEMAR/PI", processo="Numero_da_", detentor="deten", prefixo="pi-asv-",
                    separador="-", kml=nome,
                    datas={"author_dat": ("Data_da_Em", "data"), "expira_dat": ("Valida_ate", "data")})
               for nome in ("siga", "antes")]),
    "pr_asvs": dict(
        script="ASVs/Poligonos/19 - Paraná b.py", tema="asvs", uf="PR", limite="PR", saida="pr_asvs",
        filtro="pr_asv", ramos=[ramo(
            "base", source="IAT/PR", processo="nu_recb", descricao=["tp_tvdd"], detentor="nm_dtnt", cpf="n_cpf_c",
            prefixo="pr-asv-")]),
    "ro_asvs": dict(
        script="ASVs/Poligonos/17 - Rondônia.py", tema="asvs", uf="RO", limite="RO", saida="ro_asvs", ramos=[ramo(
            "base", source="SEDAM/RO", processo="car", descricao=["projeto_de"], prefixo="ro-asv-")]),
    "rr_asvs": dict(
        script="ASVs/Poligonos/18 - Roraima.py", tema="asvs", uf="RR", limite="RR", saida="rr_asvs",
        filtro="rr_asv", ramos=[ramo(
            "base", source="FEMARH/RR", processo="n_licenca", descricao=["tipo_lic"], detentor="nome_imov",
            prefixo="rr-asv-", separador="-", id_objectid=True,
            datas={"author_dat": ("vig_inicia", "flex_1900"), "expira_dat": ("vig_fim", "flex_1900")})]),
    "sc_asvs": dict(
        script="ASVs/Poligonos/20 - Santa Catarina (Tranps. ativa polígono).py", tema="asvs", uf="SC", limite="SC",
        saida="sc_asvs", filtro="sc_asv", ramos=[ramo(
            "base", source="IMA/SC", processo="auc_numero", descricao=["exploracao", "Exploraca0"],
            prefixo="sc-asv-", datas={"author_dat": ("auc_data_e", "flex_1900"),
                                      "expira_dat": ("auc_data_v", "flex_1900")})]),
    "sp_asvs": dict(
        script="ASVs/Poligonos/14 - São Paulo.py", tema="asvs", uf="SP", limite="SP", saida="sp_asvs", ramos=[ramo(
            "base", source="SEMIL/SP", processo="Num_Refere", descricao=["Classifica"], prefixo="sp-asv-",
            separador="-", datas={"author_dat": (["Ano_Refere", "Data_Refer"], "sp_asv")})]),

    # ============================ ASVs – pontos (buffer de 60 m) ============================
    "am_asvs_ponto": dict(
        script="ASVs/Pontos/02 - Amazonas (transp. ativa pontos - 2026).py", tema="asvs", uf="AM", limite="AM",
        saida="am_asvs", ramos=[ramo(
            "base", source="IPAAM/AM", processo="Nº_DO_PRO", descricao=["TIPOLOGIA_"], detentor="INTERESSAD",
            prefixo="am-asv-", pontos=True,
            datas={"author_dat": ("DATA_DA_SO", "flex_1900"), "expira_dat": ("VALIDADE_D", "flex_1900")})]),
    "ap_asvs_ponto": dict(
        script="ASVs/Pontos/03 - Amapá (pontos).py", tema="asvs", uf="AP", limite="AP", saida="ap_asvs",
        ramos=[ramo(nome, source="SEMA/AP", processo="NRO_AUTORI", cod="NRO_REGIST", descricao=["ATIVIDADE"],
                    detentor="NOME_DETEN", cpf="CPF_CNPJ_D", prefixo="ap-asv-", pontos=True,
                    datas={"author_dat": ("DATA_DE_EM", "flex_1900"), "expira_dat": ("DATA_DE_VA", "flex_1900")})
               for nome in ("asv", "uas")]),
    "ba_asvs_ponto": dict(
        script="ASVs/Pontos/04 - Bahia (pontos).py", tema="asvs", uf="BA", limite="BA", saida="ba_asvs",
        ramos=[ramo("base", source="INEMA/BA", processo="processo", descricao=["objetivo"], prefixo="ba-asv-",
                    pontos=True, datas={"author_dat": ("dtportaria", "flex_1900")})]),
    "ce_asvs_ponto": dict(
        script="ASVs/Pontos/05 - Ceará (transp. ativa pontos - 2026).py", tema="asvs", uf="CE", limite="CE",
        saida="ce_asvs", ramos=[ramo(
            "base", source="SEMACE/CE", processo="SPU", descricao=["TIPO"], detentor="INTERESSAD", cpf="CPF_CNPJ",
            prefixo="ce-asv-", pontos=True,
            datas={"author_dat": ("DATA_EMISS", "flex_1900"), "expira_dat": ("DATA_DE_VA", "flex_1900")})]),
    "rs_asvs_ponto": dict(
        script="ASVs/Pontos/14 - Rio Grande do Sul (pontos).py", tema="asvs", uf="RS", limite="RS", saida="rs_asvs",
        ramos=[ramo("base", source="FEPAM/RS", processo="PROCESSO", descricao=["RAMO_DESCR"], detentor="RAZAO_SOCI",
                    prefixo="rs-asv-", pontos=True, datas={"author_dat": ("DATA_EMISS", "flex_1900")})]),
    "sc_asvs_ponto": dict(
        script="ASVs/Pontos/20 - Santa Catarina (Transp. ativa ponto).py", tema="asvs", uf="SC", limite="SC",
        saida="sc_asvs", ramos=[ramo(
            "base", source="IMA/SC", processo="processo_n", descricao=["exploracao", "Exploraca0"], prefixo="sc-asv-",
            pontos=True, datas={"author_dat": ("auc_data_e", "flex_1900"),
                                "expira_dat": ("auc_data_v", "flex_1900")})]),

    # ============================ embargos – polígonos ============================
    "ac_embargos": dict(
        script="Embargos/Poligonos/02 - Acre.py", tema="embargos", uf="AC", limite="AC", saida="ac_embargos",
        ramos=[ramo("base", source="IMAC/AC", processo=Alt("N_PROCESSO", "N° PROCES"),
                    descricao=[Alt("DESC_AUTO", "DESCRIÇÃ")], detentor="NOME_AUTUA", prefixo="ac-emb-",
                    datas={"embargo_dt": (Alt("DATA_DO_EM", "DATA DO EM"), "flex_1980")})]),
    "am_embargos": dict(
        script="Embargos/Poligonos/05 - Amazonas.py", tema="embargos", uf="AM", limite="AM", saida="am_embargos",
        # Além da camada do próprio IPAAM, o ICV processa as camadas "Áreas Embargadas (IBAMA)" e
        # "Áreas Embargadas (ICMBio)" publicadas pelo IPAAM, tratadas como estaduais (aba
        # "Padronização dados - Polígonos" da planilha de controle e reunião de 08/12/2026).
        ramos=[
            ramo("base", source="IPAAM/AM", processo="n_termo", descricao=["des_termo"], detentor="nom_pessoa",
                 cpf="cpf_cnpj_s", prefixo="am-emb-", datas={"embargo_dt": ("data_termo", "flex_1980")}),
            ramo("ibama", source="IPAAM/AM", processo="num_proces", descricao=["des_tad"], detentor="nome_embar",
                 cpf="cpf_cnpj_e", prefixo="am-emb-", opcional=True, acao="IBAMA",
                 # na camada do IPAAM a data vem como DD/MM/AAAA HH:MM:SS (no IBAMA, AAAA-MM-DD)
                 datas={"embargo_dt": ("dat_embarg", "flex_1980")}),
            ramo("icmbio", source="IPAAM/AM", processo=lambda g: pd.Series(" ", index=g.index), cod=lambda g: "",
                 descricao=["desc_infra"], detentor="autuado", prefixo="am-emb-", opcional=True,
                 acao="ICMBio")]),
    "ce_embargos": dict(
        script="Embargos/Poligonos/06 - Ceará (poligonos) a.py + b.py", tema="embargos", uf="CE", limite="CE",
        saida="ce_embargos", ramos=[
            ramo("a", source="SEMACE/CE", processo="termo", prefixo="ce-emb-", id_objectid=True,
                 datas={"embargo_dt": ("termo", "ce_termo"), "charged_at": ("auto", "ce_termo")}),
            # base b: termos de embargo do IBAMA (2021) republicados pela SEMACE
            ramo("b", source="SEMACE/CE", processo="numprocess", descricao=["infracao"], prefixo="ce-emb-",
                 id_objectid=True, acao="IBAMA")]),
    "df_embargos": dict(
        script="Embargos/Poligonos/07 - Distrito Federal.py", tema="embargos", uf="DF", limite="DF",
        saida="df_embargos", ramos=[ramo(
            "base", source="IBRAM/DF", processo="processo_s", descricao=["status_emb"], prefixo="df-emb-",
            datas={"embargo_dt": ("ano_embarg", "ano")})]),
    "es_embargos": dict(
        script="Embargos/Poligonos/08 - ES - Filtro - Embargos.py + 08 - Espirito Santo.py", tema="embargos",
        uf="ES", limite="ES", saida="es_embargos", filtro_entrada="es_embargos", ramos=[ramo(
            "base", source="IDAF/ES", processo="PROCESSO", descricao=["ITEM", "SUBITEM"], sep_desc="-",
            prefixo="es-emb-", separador="-",
            datas={"embargo_dt": ("IUF_DATA", "es_data"), "charged_at": ("DATA_DA_VI", "es_data")})]),
    "go_embargos": dict(
        script="Embargos/Poligonos/09 - Goiás_embargo.py", tema="embargos", uf="GO", limite="GO",
        saida="go_embargos", ramos=[ramo(
            "base", source="SEMAD/GO", processo="codigo_pro", descricao=["categoria"], detentor="nome_razao",
            cpf="cpf_cnpj", prefixo="go-emb-", apagar="desembargos",
            datas={"embargo_dt": ("data_criac", "data_1980")})]),
    "mg_embargos": dict(
        script="Embargos/Poligonos/22 - Minas Gerais.py", tema="embargos", uf="MG", limite="MG",
        saida="mg_embargos", ramos=[ramo(
            "base", source="SEMAD/MG", processo="num_ai", descricao=["descricao_"], prefixo="mg-emb-",
            datas={"embargo_dt": ("data_fisca", "flex_1900")})]),
    "mt_embargos": dict(
        script="Embargos/Poligonos/10 - Mato Grosso_Embargo.py", tema="embargos", uf="MT", limite="MT",
        saida="mt_embargos", ramos=[
            ramo("sema", source="SEMA/MT", processo="N_PROCESSO", descricao=["DANO"], detentor="NOME", cpf="cpf_cnpj",
                 prefixo="mt-emb-", apagar="desembargos_sema", datas={"embargo_dt": ("DAT_LAVRAT", "mt_texto")}),
            ramo("siga", source="SEMA/MT", processo="NUMERO_TER", descricao=["DESCRICAO_"], detentor="nome_razao",
                 cpf="CPFCNPJ", prefixo="mt-emb", apagar="desembargos_siga",
                 datas={"embargo_dt": ("DATA_ENVIO", "mt_siga"), "charged_at": ("DATA_DO_AU", "mt_siga")})]),
    "pa_embargos": dict(
        script="Embargos/Poligonos/11 - Pará.py", tema="embargos", uf="PA", limite="PA", saida="pa_embargos",
        ramos=[ramo(nome, source="SEMAS/PA", processo=proc, cod=_pa_cod(*campos), descricao=["Status"],
                    prefixo="pa-emb-", id_objectid=True,
                    datas={"embargo_dt": ("Dat_Depois", "flex_1980"), "charged_at": ("DIFISC_dat", "flex_1980")})
               for nome, campos, proc in [
                   ("manual", ("P_SemCAR_1", "P_ComCAR_1"), concatenar("P_SemCAR_1", "P_ComCAR_1")),
                   ("automatizado", ("P_SemCAR", "P_ComCAR"), concatenar("P_SemCAR", "P_ComCAR")),
                   ("sem_sobreposicao", ("P_SemCAR", "P_ComCAR"), concatenar("P_SemCAR", "P_ComCAR", sep="-"))]]),
    "pi_embargos": dict(
        script="embargos_PI.R + 13 - Piauí_embargos.py", tema="embargos", uf="PI", limite="PI", saida="pi_embargos",
        ramos=[ramo("base", source="SEMAR/PI", processo="Num_auto", descricao=["Descricao"], detentor="autuado",
                    prefixo="pi-emb-", kml="embargo", datas={"embargo_dt": ("Data_Reg", "data")})]),
    "ro_embargos": dict(
        script="Embargos/Poligonos/16 - Rondônia - Julho 2026.py", tema="embargos", uf="RO", limite="RO",
        saida="ro_embargos", ramos=[ramo(
            "base", source="SEDAM/RO", processo=ro_processo, cod=ro_cod, descricao=[ro_descricao],
            prefixo="ro-emb-", separador="-", apagar="desembargos",
            datas={"embargo_dt": ("data", "flex_1900")})]),
    "rr_embargos": dict(
        script="Embargos/Poligonos/17 - Roraima CIPA + FEMARH + IBAMA", tema="embargos", uf="RR", limite="RR",
        saida="rr_embargos", ramos=[
            ramo("cipa", source="CIPA/RR", processo="n_auto", descricao=["crime_amb"], cpf="cpf_cnpj",
                 prefixo="rr-emb-", separador="-", id_objectid=True,
                 datas={"embargo_dt": ("data_auto", "flex_1980"), "charged_at": ("data_auto", "flex_1980")}),
            ramo("femarh", source="FEMARH/RR", processo="n_auto", descricao=["crime_amb"], cpf="cpf_cnpj",
                 prefixo="rr-emb-", separador="-", id_objectid=True,
                 datas={"embargo_dt": ("data_auto", "flex_1980"), "charged_at": ("data_auto", "flex_1980")}),
            # O script original grava source = "FEMARH/RR" também para a base do IBAMA (mantido).
            ramo("ibama", source="FEMARH/RR", processo=rr_ibama_processo, descricao=["des_tad"],
                 detentor="nome_embar", cpf="cpf_cnpj_e", prefixo="rr-emb-", separador="-", acao="IBAMA",
                 datas={"embargo_dt": ("dat_embarg", "federal_embargo")})]),
    "sp_embargos": dict(
        script="Embargos/Poligonos/18 - São Paulo.py", tema="embargos", uf="SP", limite="SP", saida="sp_embargos",
        ramos=[ramo("base", source="SEMIL/SP", processo="NumeroBole", descricao=["NomGrupoIn"], prefixo="sp-emb-",
                    separador="-", datas={"embargo_dt": ("DataInfrac", "flex_1980")})]),
    # Segundo script de embargos de SP (recebido em dez/2026): intervenções do Painel Verde (CETESB/CFA),
    # uma camada por ano. Sai em arquivo próprio (sufixo _painel_verde) e entra na consolidação nacional.
    "sp_embargos_painel_verde": dict(
        script="Embargos/Poligonos/18 - São Paulo - Painel Verde.py", tema="embargos", uf="SP", limite="SP",
        saida="sp_embargos", sufixo="_painel_verde",
        ramos=[ramo("base", source="SEMIL/SP", processo="Num_Refere", descricao=["TipoInterv"], prefixo="sp-emb-",
                    separador="-", datas={"embargo_dt": (["Ano_Refere", "Data_Refer"], "sp_painel_verde")})]),

    # ============================ embargos – pontos (buffer de 60 m) ============================
    "am_embargos_ponto_a": dict(
        script="Embargos/Pontos/05 - Amazonas (transp ativa - pontos) a.py", tema="embargos", uf="AM", limite="AM",
        saida="am_embargos", sufixo="_a", ramos=[ramo(
            "base", source="IPAAM/AM", processo="Nº_DO_TER", descricao=["DESCRIÇÃ"], detentor="INSTITUIÇ",
            prefixo="am-emb-", id_objectid=True, pontos=True, datas={"embargo_dt": ("Nº_DO_TER", "am_termo")})]),
    "am_embargos_ponto_b": dict(
        script="Embargos/Pontos/05 - Amazonas (transp ativa - pontos) b.py", tema="embargos", uf="AM", limite="AM",
        # No ICV, lê am_embargos_shp_export_rev: a planilha am_embargos_emerg_shp_export.csv (alertas,
        # 92.165 linhas) convertida em pontos pelas colunas lat_centro e long_centr. Aqui a planilha é
        # lida direto. (O am_embargos_emerg_shp_rev, padrão no script, é a base do script c.)
        saida="am_embargos", sufixo="_b", ramos=[ramo(
            "base", source="IPAAM/AM", processo="codigo_emb", descricao=["tipo"], prefixo="am-emb-", pontos=True,
            datas={"embargo_dt": ("dat_antes", "flex_1900"), "charged_at": ("dat_depois", "flex_1900")})]),
    "am_embargos_ponto_c": dict(
        script="Embargos/Pontos/05 - Amazonas (transp ativa - pontos) c.py", tema="embargos", uf="AM", limite="AM",
        saida="am_embargos", sufixo="_c", ramos=[ramo(
            "base", source="IPAAM/AM", processo="cod_origem", descricao=["justificat"], detentor="nome_pesso",
            cpf="cpf_cnpj_p", prefixo="am-emb-", pontos=True, datas={"embargo_dt": ("data_lavra", "flex_1900")})]),
    "am_embargos_ponto_passiva": dict(
        script="Embargos/Pontos/05 - Amazonas (transp passiva - pontos).py", tema="embargos", uf="AM",
        fora_da_rotina="base passiva (TEI_GEFA_DESMATAMENTO_2024) que já está no histórico; segundo o ICV, não "
                       "entra no processamento mensal",
        limite="AM", saida="am_embargos", sufixo="_passiva", ramos=[ramo(
            "base", source="IPAAM/AM", processo="CÓDIGO_DO", descricao=["JUSTIFICAT"], prefixo="am-emb-",
            pontos=True, transparencia="Passiva", datas={"embargo_dt": ("DATA_DA_LA", "flex_1900")})]),
    "ap_embargos_ponto": dict(
        script="Embargos/Pontos/04 - Amapá.py", tema="embargos", uf="AP", limite="AP", saida="ap_embargos",
        ramos=[ramo("base", source="SEMA/AP", processo="Número_do", descricao=["Fundamento", "Atividade_"],
                    sep_desc="-", detentor="Nome_do_Re", cpf="CPF_ou_CNP", prefixo="ap-emb-", id_objectid=True,
                    pontos=True, datas={"embargo_dt": ("Data_da_La", "flex_1900")})]),
    "ce_embargos_ponto": dict(
        script="Embargos/Pontos/06 - Ceará (pontos) a.py / b.py", tema="embargos", uf="CE", limite="CE",
        saida="ce_embargos", ramos=[ramo(
            "base", source="SEMACE/CE", processo="termo", prefixo="ce-emb-", pontos=True,
            datas={"embargo_dt": ("termo", "ano_texto"), "charged_at": ("auto", "ano_texto")})]),
    "go_embargos_ponto": dict(
        script="Embargos/Pontos/09 - Goiás (pontos).py", tema="embargos", uf="GO", limite="GO", saida="go_embargos",
        ramos=[ramo("base", source="SEMAD/GO", processo=so_numeros("numero_pro"), cod="codigo_pro",
                    descricao=[concatenar("categoria", "sub_catego")], detentor="nome_razao", cpf="cpf_cnpj",
                    prefixo="go-emb-", apagar="desembargos", pontos=True,
                    datas={"embargo_dt": ("data_criac", "flex_1900")})]),
    "mt_embargos_ponto": dict(
        script="Embargos/Pontos/10 - Mato Grosso (pontos).py", tema="embargos", uf="MT", limite="MT",
        saida="mt_embargos", ramos=[ramo(
            "base", source="SEMA/MT", processo="NUMERO_TER", descricao=["DESCRICAO_"], detentor="nome_razao",
            cpf="CPFCNPJ", prefixo="mt-emb-", apagar="desembargos", pontos=True,
            datas={"embargo_dt": ("DATA_ENVIO", "flex_1900"), "charged_at": ("DATA_DO_AU", "flex_1900")})]),
    "ro_embargos_ponto": dict(
        script="Embargos/Pontos/16 - Rondônia (pontos) não finalizado.py", tema="embargos", uf="RO", limite="RO",
        saida="ro_embargos", ramos=[ramo(
            "base", source="SEDAM/RO", processo=lambda g: pd.Series(" ", index=g.index), cod=lambda g: "",
            descricao=["infracao"], cpf="CPF", prefixo="ro-emb-", pontos=True, transparencia="Passiva")]),
    "rr_cipa_embargos_ponto": dict(
        script="Embargos/Pontos/17 - Roraima (pontos - transp. ativa) CIPA.py", tema="embargos", uf="RR",
        limite="RR", saida="rr_cipa_embargos", ramos=[ramo(
            "base", source="CIPA/RR", processo="n_proc_sei", descricao=["crime_amb"], cpf="cpf_cnpj",
            prefixo="rr-emb-", pontos=True, datas={"embargo_dt": ("data_auto", "flex_1900")})]),
    "rr_femarh_embargos_ponto": dict(
        script="Embargos/Pontos/17 - Roraima (pontos - transp. ativa) FEMARH.py", tema="embargos", uf="RR",
        limite="RR", saida="rr_femarh_embargos", ramos=[ramo(
            "base", source="FEMARH/RR", processo="n_proc_sei", descricao=["crime_amb"], cpf="cpf_cnpj",
            prefixo="rr-emb-", pontos=True, datas={"embargo_dt": ("data_auto", "flex_1900")})]),
    "rs_embargos_ponto": dict(
        script="Embargos/Pontos/15 - Rio Grande do Sul (pontos).py", tema="embargos", uf="RS", limite="RS",
        saida="rs_embargos", ramos=[ramo(
            "base", source="FEPAM/RS", processo="PROCESSO", descricao=["DESCRICAO_"], detentor="NOME_AUTUA",
            prefixo="rs-emb-", pontos=True, datas={"embargo_dt": ("DATA_ENTRA", "flex_1900")})]),
    "to_embargos_ponto": dict(
        script="Embargos/Pontos/19 - Tocantins (pontos - transp. ativa).py", tema="embargos", uf="TO", limite="TO",
        saida="to_embargos", ramos=[ramo(
            "base", source="NATURATINS/TO", processo="CÓDIGO", prefixo="to-emb-", pontos=True)]),
}


FLUXOS.update(build_flows(ramo, Alt))


def _valores(gdf, spec):
    """Valores de um campo de origem como texto (nome, Alt(...) ou função)."""
    if callable(spec):
        resultado = spec(gdf)
        if isinstance(resultado, str):
            return pd.Series(resultado, index=gdf.index)
        return resultado.map(texto)
    if isinstance(spec, Alt):
        saida = pd.Series("", index=gdf.index)
        colunas = [c for c in (comum.campo(gdf, n, obrigatorio=False) for n in spec) if c is not None]
        if not colunas:
            raise KeyError(f"Nenhum dos campos {list(spec)} foi encontrado na base.")
        for col in colunas:
            saida = saida.where(saida.str.strip() != "", gdf[col].map(texto))
        return saida
    return gdf[comum.campo(gdf, spec)].map(texto)


def _origem_datas(gdf, origem):
    if isinstance(origem, list):  # regra com mais de um campo (ex.: SP, ano + data de referência)
        colunas = [gdf[comum.campo(gdf, n)] for n in origem]
        return pd.Series(list(zip(*colunas)), index=gdf.index)
    if isinstance(origem, Alt):
        return _valores(gdf, origem)
    return gdf[comum.campo(gdf, origem)]


def _opcional(gdf, spec, destino, entrada):
    """Campos descritivos (detentor, CPF/CNPJ, descrição): se a fonte deixou de publicar o campo,
    o fluxo continua com o campo em branco e avisa no log."""
    if not spec:
        return pd.Series(" ", index=gdf.index)
    try:
        return _valores(gdf, spec)
    except KeyError as erro:
        log.warning("  %s: %s -> %s fica em branco", entrada, erro, destino)
        return pd.Series(" ", index=gdf.index)


def padronizar(gdf, nome_fluxo, fluxo, r, data_base, relatorio):
    """Monta a tabela no esquema padrão do ICV a partir dos campos da base de origem."""
    federal = fluxo["uf"] == "BR"
    embargo = fluxo["tema"] == "embargos"
    autos = fluxo["tema"] == "autos"

    out = gpd.GeoDataFrame(geometry=gdf.geometry.copy(), crs=gdf.crs)
    out["detentor"] = _opcional(gdf, r["detentor"], "detentor", r["entrada"]).str.slice(0, TAMANHO_TEXTO)
    out["cpf_cnpj_d"] = _opcional(gdf, r["cpf"], "cpf_cnpj_d", r["entrada"])
    out["source"] = r["source"]
    out["uf"] = _valores(gdf, "uf") if federal else (r["uf"] or fluxo["uf"])

    out["source_action"] = r.get("acao") or r["source"].split("/")[0].strip()
    processo = _valores(gdf, r["processo"])
    out["src_cd_pro"] = processo

    # source_cod = [uf] + prefixo + nº do registro na base original + [separador] + processo
    numero = gdf["_linha"] + (1 if r["id_objectid"] else 0)
    numero = numero.map(lambda n: str(int(n)))
    inicio = out["uf"].str.lower() if federal and not autos else ""
    final = processo if r["cod"] is None else _valores(gdf, r["cod"])
    out["source_cod"] = inicio + r["prefixo"] + numero + r["separador"] + final

    partes = [(_valores(gdf, d) if autos else _opcional(gdf, d, "descriptio", r["entrada"])) for d in r["descricao"]]
    if partes:
        desc = partes[0]
        for p in partes[1:]:
            desc = desc + r["sep_desc"] + p
        out["descriptio"] = desc.str.slice(0, TAMANHO_TEXTO)
    else:
        out["descriptio"] = " "

    # Datas
    campos_data = ["infrac_dat"] if autos else (["embargo_dt", "charged_at"] if embargo else ["author_dat", "expira_dat"])
    for destino in campos_data:
        out[destino] = None
    limite_futuro = date.fromisoformat(data_base)
    for destino, (origem, modo) in r["datas"].items():
        convertidas = _origem_datas(gdf, origem).map(lambda v: converter(v, modo))
        futuras = 0
        if destino != "expira_dat":
            # Regra combinada com o ICV: data de ação posterior à data-base da coleta fica vazia.
            def _filtra(v):
                return v if (not v or date.fromisoformat(v) <= limite_futuro) else ""
            futuras = int(convertidas.map(lambda v: bool(v) and date.fromisoformat(v) > limite_futuro).sum())
            convertidas = convertidas.map(_filtra)
        out[destino] = convertidas.where(convertidas.ne(""), None)
        relatorio.append(dict(etapa=f"{r['entrada']}: datas {destino}",
                              vazias=int(out[destino].isna().sum()), futuras_esvaziadas=futuras))

    out["dat_d_base"] = data_base
    out["transparen"] = r["transparencia"]
    if r["pontos"]:
        out["buff_raio"] = f"{RAIO_PONTOS} m"
    out["aif_area" if autos else "embarg_are" if embargo else "asv_area"] = comum.area_ha(out)
    out["jurisdicti"] = "Federal" if federal else "Estadual"

    colunas = list(CAMPOS_AUTOS if autos else CAMPOS_EMBARGOS if embargo else CAMPOS_ASVS)
    if r["pontos"]:
        colunas.insert(colunas.index("transparen") + 1, "buff_raio")
    if INCLUIR_SOURCE_ACTION:
        colunas.insert(colunas.index("src_cd_pro") + 1, "source_action")
    cortados = {}
    for col, tam in TAMANHOS.items():
        if col in out.columns:
            longos = out[col].map(lambda v: isinstance(v, str) and len(v) > tam)
            if longos.any():
                cortados[col] = int(longos.sum())
                out.loc[longos, col] = out.loc[longos, col].str.slice(0, tam)
    if cortados:
        relatorio.append(dict(etapa=f"{r['entrada']}: textos cortados no tamanho da planilha de controle",
                              **cortados))
    result = out[colunas + ["geometry"]]
    if comum.DESKTOP.get() is not None:
        result = comum.DESKTOP.get().annotate(result, gdf, r, data_base)
    return result


# --------------------------------------------------------------------------------------
# Filtros (SelectLayerByAttribute)
# --------------------------------------------------------------------------------------

def filtro_es(gdf, relatorio):
    """08 - ES - Filtro - Embargos: mantém os registros com Nº_IUF_EM > '0'."""
    colunas = [c for c in gdf.columns if re.sub(r"[^a-z]", "", c.casefold()) in ("niufem", "nºiufem")]
    if not colunas:
        log.warning("  ES: campo Nº_IUF_EM não encontrado; considerando a base já filtrada.")
        return gdf
    manter = gdf[colunas[0]].map(texto) > "0"  # comparação de texto, como no SQL do ArcGIS
    relatorio.append(dict(etapa="filtro ES (Nº_IUF_EM > '0')", removidos=int((~manter).sum()),
                          restantes=int(manter.sum())))
    return gdf[manter].copy()


def _sem_acento(s):
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


# Santa Catarina: tipos que o script separa como "não utilizados". No script, os nomes estão
# com acentos corrompidos ("Corte de /rvores Isoladas - em trea rural..."); aqui a comparação
# é feita sem acentos, pelo início de cada tipo.
SC_NAO_UTILIZADAS = re.compile(
    r"^(aproveitamento de material lenhoso - (com risco|derrubado)"
    r"|corte de .{0,2}rvores isoladas - em .{0,2}rea (rural|urbana)"
    r"|explora.{1,3}o do palmiteiro - plantado)")

PR_TIPOS = {"Autorização de Supressão de Vegetação - ASV", "Uso Alternativo do Solo"}


def filtro_manter(out, nome_filtro):
    """Máscara dos registros que vão para a base principal (_filtrada)."""
    d = out["descriptio"].fillna("")
    if nome_filtro == "go_sga":
        return d.isin(["Desmatamento", "Renovação de licença para desmatamento"])
    if nome_filtro == "mt_asv":
        return ~d.str.lower().str.contains("geral|isolad", regex=True)
    if nome_filtro == "ms_asv":                       # descriptio LIKE '%Emitida'
        return d.str.lower().str.endswith("emitida")
    if nome_filtro == "rr_asv":                       # descriptio IN ('AUAS', 'ASV')
        return d.isin(["AUAS", "ASV"])
    if nome_filtro == "pr_asv":
        return d.isin(PR_TIPOS) | out["src_cd_pro"].eq("24101462")
    if nome_filtro == "sc_asv":
        return ~d.map(lambda v: bool(SC_NAO_UTILIZADAS.match(_sem_acento(v))))
    raise ValueError(f"Filtro desconhecido: {nome_filtro}")


def separar_federal(out, relatorio):
    """Scripts 00 - BRASIL ASV: divide a base padronizada em filtrada e não aproveitada."""
    biomas = comum.ler_limite("BIOMAS")
    caatinga = biomas[biomas[comum.campo(biomas, "Bioma")] == "Caatinga"]
    if caatinga.empty:
        raise ValueError("Mapa de biomas sem o polígono da Caatinga.")
    area_caatinga = caatinga.to_crs(out.crs).geometry.union_all()
    shapely.prepare(area_caatinga)
    na_caatinga = out.intersects(area_caatinga)
    pmfs = out["descriptio"].eq("PMFS/POA")

    regra_f = REGRAS_FEDERAIS["filtered"]
    sel_f = out["src_cd_pro"].isin(regra_f["processes"]) | out["descriptio"].isin(regra_f["descriptions"])
    filtrada = ~sel_f | (pmfs & na_caatinga)

    regra_n = REGRAS_FEDERAIS["unused"]
    sel_n = out["src_cd_pro"].isin(regra_n["processes"]) | out["descriptio"].isin(regra_n["descriptions"])
    nao_aproveitada = sel_n | (pmfs & ~na_caatinga)

    duplicados = int((filtrada & nao_aproveitada).sum())
    if duplicados:
        log.warning("  %d registros aparecem nas duas saídas (caso já existente no fluxo original).", duplicados)
    relatorio.append(dict(etapa="filtro federal ASV", filtrada=int(filtrada.sum()),
                          nao_aproveitada=int(nao_aproveitada.sum()), nas_duas=duplicados))
    return out[filtrada].copy(), out[nao_aproveitada].copy()


# --------------------------------------------------------------------------------------
# Execução
# --------------------------------------------------------------------------------------

def _preparar_entrada(cfg, papel, relatorio, kml=None, pontos=False, limite=None):
    caminho = cfg.get(papel)
    if not caminho:
        raise ValueError(f"Configure o caminho de '{papel}' no arquivo de configuração.")
    # Planilhas (Excel/CSV): colunas de coordenadas podem ser indicadas no config com
    # <entrada>_lat / <entrada>_lon, <entrada>_coordenadas ou a aba com <entrada>_aba.
    opcoes_tabela = {k: cfg.get(f"{papel}_{k}") for k in ("lat", "lon", "coordenadas", "aba")}
    gdf = comum.ler_camadas(caminho, cfg.get(f"{papel}_codificacao"), cfg.get(f"{papel}_camada"),
                            opcoes_tabela, limite)
    if comum.INSPECIONAR.get():
        comum.INSPECIONAR.get()(gdf, papel)
    gdf["_linha"] = np.arange(len(gdf))  # posição original (usada no source_cod)
    relatorio.append(dict(etapa=f"{papel}: leitura", registros=len(gdf)))
    if kml:
        gdf = extrair_kml_pi(gdf, kml)
    comum.conferir_geometria(gdf, pontos, papel)
    gdf = comum.reparar(gdf, relatorio, papel)
    gdf = comum.para_albers(gdf, relatorio, papel)
    if pontos:
        gdf = comum.buffer_pontos(gdf, RAIO_PONTOS, relatorio, papel)
    return gdf


def nomes_entradas(fluxo):
    """Chaves de caminho que o fluxo espera no config (bases e desembargos)."""
    nomes = []
    for r in fluxo["ramos"]:
        nomes += [r["entrada"]] + ([r["apagar"]] if r["apagar"] else [])
    return nomes


def executar_fluxo(nome, cfg, pasta_saida, versao_mapbiomas=True):
    """Executa um fluxo e grava os shapefiles. Devolve o relatório de etapas."""
    fluxo = FLUXOS[nome]
    if fluxo.get("fora_da_rotina"):
        log.warning("%s fora da rotina mensal. %s", nome, fluxo["fora_da_rotina"])
    if fluxo.get("blocked"):
        raise ValueError(fluxo["blocked"])
    relatorio = []
    for note in fluxo.get("notes", []):
        log.warning(note)
    comum.iniciar_resumo()
    log.info("Fluxo %s (%s)", nome, fluxo["script"])
    limite = comum.ler_limite(fluxo["limite"])
    pontos = any(r["pontos"] for r in fluxo["ramos"])

    partes = []
    offset = 0
    for r in fluxo["ramos"]:
        papel = r["entrada"]
        if r.get("opcional") and not cfg.get(papel):
            log.warning("  %s: camada %s não configurada. O fluxo segue sem ela.", nome, papel)
            continue
        data_base = str(cfg.get(f"data_base_{papel}") or cfg.get("data_base") or "")
        if not data_base:
            raise ValueError(f"{nome}: informe data_base (AAAA-MM-DD) no arquivo de configuração.")
        date.fromisoformat(data_base)

        gdf = _preparar_entrada(cfg, papel, relatorio, kml=r["kml"], pontos=r["pontos"], limite=limite)
        if fluxo.get("autos_prepared") == "merge":
            uf = "GO" if papel == "base" else papel.upper()
            if gdf.empty or "uf" not in gdf or not gdf["uf"].fillna("").astype(str).str.strip().str.upper().eq(uf).all():
                raise ValueError(f"{uf}: informe polígonos de autos preparados com campo uf igual a {uf} em todos os registros.")
            if "buff_raio" in gdf and gdf["buff_raio"].fillna("").astype(str).str.strip().ne("").any():
                raise ValueError(f"{uf}: buffers de pontos não substituem polígonos de autos.")
        if fluxo.get("filtro_entrada") == "es_embargos":
            gdf = filtro_es(gdf, relatorio)
        if r["apagar"]:
            # Desembargos de pontos também recebem o buffer de 60 m antes do Erase (GO e MT)
            desemb = _preparar_entrada(cfg, r["apagar"], relatorio, pontos=r["pontos"], limite=limite)
            gdf = comum.subtrair(gdf, desemb, relatorio, papel)
        gdf = comum.dentro_do_limite(gdf, limite, relatorio, papel)
        if fluxo.get('autos_prepared'):
            if fluxo["autos_prepared"] == "merge" and gdf.empty:
                raise ValueError(f"{uf}: nenhum polígono utilizável no limite nacional.")
            required = CAMPOS_AUTOS
            missing = [c for c in required if c not in gdf.columns]
            if missing:
                raise ValueError('Consolidação/filtro exige autos já preparados: '+', '.join(missing))
            expected_source = {'icmbio':'ICMBio/BR','ibama':'IBAMA/BR'}.get(papel)
            if fluxo['autos_prepared']=='erase' and expected_source and not gdf['source'].eq(expected_source).all():
                raise ValueError(f'{papel}: esperado source {expected_source} na base preparada.')
            gdf['aif_area'] = comum.area_ha(gdf)
            partes.append(gdf)
        else:
            if fluxo['tema']=='autos' and len(fluxo['ramos'])>1:
                gdf['_linha'] += offset
                offset = int(gdf['_linha'].max())+1 if len(gdf) else offset
            partes.append(padronizar(gdf, nome, fluxo, r, data_base, relatorio))

    comum.gravar_descartes(Path(pasta_saida) / "logs", nome)
    if fluxo.get('autos_prepared') == 'erase':
        federais = comum.juntar(partes[1:])
        partes = [comum.subtrair(partes[0], federais, relatorio, 'autos estaduais versus federais', motivo='auto estadual totalmente coberto por autos federais'), federais]
        for part in partes:
            part['aif_area'] = comum.area_ha(part)
    out = comum.juntar(partes)  # Merge (MT: SEMA + SIGA; PI: SIGA + antes do SIGA; PA: 3 bases LDI)
    if out is None:
        log.warning("  %s: nenhum registro após o processamento.", nome)
        return relatorio

    data_nome = str(cfg.get("data_base") or cfg.get(f"data_base_{fluxo['ramos'][0]['entrada']}")).replace("-", "")
    geometria = "ponto" if pontos else "poligono"
    base_nome = f"{fluxo['saida']}_{data_nome}_{geometria}{fluxo.get('sufixo', '')}"

    filtro = fluxo.get("filtro")
    if filtro == "federal_asv":
        principal, extra = separar_federal(out, relatorio)
        saidas = {base_nome + "_filtrada": principal, base_nome + "_nao_aproveitadas": extra}
    elif filtro:
        manter = filtro_autos(out, filtro.removeprefix('autos_')) if filtro.startswith('autos_') else filtro_manter(out, filtro)
        relatorio.append(dict(etapa=f"filtro {filtro}", filtrada=int(manter.sum()),
                              nao_utilizadas=int((~manter).sum())))
        saidas = {base_nome + "_filtrada": out[manter].copy(), base_nome + "_nao_utilizadas": out[~manter].copy()}
    else:
        saidas = {base_nome: out}

    for nome_arq, gdf in saidas.items():
        comum.salvar_shapefile(gdf, pasta_saida, nome_arq, relatorio)
        if versao_mapbiomas and not nome_arq.endswith(("_nao_utilizadas", "_nao_aproveitadas")):
            sem_pessoais = gdf.drop(columns=CAMPOS_PESSOAIS)
            comum.salvar_shapefile(sem_pessoais, Path(pasta_saida) / "mapbiomas", nome_arq, relatorio)
    return relatorio
