"""Regras de autos de infração recebidas em 28/11/2026; sem executar ArcPy."""

import json
import re
import sqlite3
from pathlib import Path

import pandas as pd

from . import comum
from .datas import texto

CAMPOS_AUTOS = [
    "detentor",
    "cpf_cnpj_d",
    "source",
    "uf",
    "source_cod",
    "src_cd_pro",
    "descriptio",
    "infrac_dat",
    "dat_d_base",
    "transparen",
    "aif_area",
    "jurisdicti",
]
FILTROS = json.loads(Path(__file__).with_name("autos_filtros.json").read_text(encoding="utf-8"))


def prioridade(*names):
    def values(frame):
        result = pd.Series("", index=frame.index)
        if not any(comum.campo(frame, name, obrigatorio=False) for name in names):
            raise KeyError("Campos de descrição ausentes: " + ", ".join(names))
        for name in names:
            col = comum.campo(frame, name, obrigatorio=False)
            if col is None:
                continue
            value = frame[col].map(texto).str.strip()
            value = value.where(~value.str.fullmatch(r"[-/.]*"), "")
            result = result.where(result.ne(""), value)
        return result

    return values


def filtro(frame, rule):
    # SQL fixo dos três modelos revisados; atributos são parâmetros, nunca código.
    sql = FILTROS[rule]
    remainder = re.sub(
        r"UPPER\(descriptio\)\s+(?:NOT\s+)?LIKE\s+'[^']*'|\bAND\b|\bOR\b|[()\s]", "", sql
    )
    if remainder:
        raise ValueError("Filtro de autos contém expressão não suportada.")
    with sqlite3.connect(":memory:") as db:
        db.create_function("UPPER", 1, lambda v: v.upper() if v is not None else None)
        db.execute("PRAGMA case_sensitive_like=ON")
        db.execute("CREATE TABLE dados (pos INTEGER, descriptio TEXT)")
        db.executemany(
            "INSERT INTO dados VALUES (?, ?)",
            enumerate(frame.descriptio.map(lambda v: None if pd.isna(v) else str(v))),
        )
        positions = {row[0] for row in db.execute("SELECT pos FROM dados WHERE " + sql)}
    return pd.Series([i in positions for i in range(len(frame))], index=frame.index)


def build_flows(ramo, Alt):
    flows = {}

    def add(
        key,
        uf,
        agency,
        process,
        description,
        holder=None,
        tax=None,
        date_field=None,
        date_mode="autos_data",
        points=True,
        rule="geral",
        cod=None,
        roles=("base",),
        prefix=None,
        sep=" - ",
        notes=(),
        blocked=None,
    ):
        source = agency + "/" + ("BR" if uf == "BRA" else uf)
        branches = [
            ramo(
                role,
                source=source,
                processo=process,
                descricao=description,
                detentor=holder,
                cpf=tax,
                datas={"infrac_dat": (date_field, date_mode)} if date_field else {},
                prefixo=prefix or uf.lower().replace("bra", "br") + "-atif-",
                pontos=points,
                cod=cod,
                sep_desc=sep,
            )
            for role in roles
        ]
        flows[key] = dict(
            script=key,
            tema="autos",
            uf="BR" if uf == "BRA" else uf,
            limite=uf,
            saida=key,
            ramos=branches,
            filtro="autos_" + rule if rule else None,
            notes=list(notes),
            blocked=blocked,
        )

    add("pi_autos_pontos", "PI", "SEMAR", "Name", ["enquadr"], "autuad_", date_field="dt_infr")
    add(
        "pr_autos_poligonos",
        "PR",
        "IAT",
        "num_pol",
        [],
        points=False,
        notes=[
            "PR: descrição e data vazias no script; o filtro remove todos os registros sem descrição compatível. IDs usam posição da entrada, não OBJECTID temporário."
        ],
    )
    add(
        "rs_autos_pontos",
        "RS",
        "FEPAM",
        "PROCESSO",
        ["DESCRICAO"],
        "NOME_AUTUA",
        date_field="DATA_ENTRA",
        date_mode="autos_dmy",
    )
    add(
        "go_autos_pontos",
        "GO",
        "SEMAD",
        Alt("codigo_pro", "codigo"),
        ["categoria"],
        "nome_razao",
        "cpf_cnpj",
        "data_criac",
    )
    add(
        "br_ibama_autos_pontos",
        "BRA",
        "IBAMA",
        "num_auto_infracao",
        [prioridade("des_auto_infracao", "des_infracao", "tipo_infracao")],
        "nome_infrator",
        "cpf_cnpj_infrator",
        "nu_processo_formatado",
        "autos_ano_processo",
    )
    add(
        "ms_autos_pontos",
        "MS",
        "IMASUL",
        "numeroterm",
        ["motivoautu"],
        "nomepropri",
        "cpfoucnpjp",
        "datalavrad",
    )
    add(
        "br_icmbio_autos_pontos",
        "BRA",
        "ICMBio",
        "numero_ai",
        [prioridade("desc_ai", "desc_sanc", "tipo_infra")],
        "autuado",
        "cpf_cnpj",
        "data",
    )
    add(
        "mt_autos_poligonos",
        "MT",
        "SEMA",
        "NUMERO_AUT",
        ["TIPO"],
        "nome_razao",
        "CPFCNPJ",
        "DATA_DO_AU",
        points=False,
    )
    add(
        "ce_autos_pontos_2",
        "CE",
        "SEMACE",
        "auto",
        ["INFRACAO"],
        "AUTUADO",
        "CPF_CNPJ",
        "data_lavra",
        "autos_data",
        roles=("base", "periodo_2019_2024"),
    )
    add(
        "ce_autos_pontos_1",
        "CE",
        "SEMACE",
        "auto",
        ["INFRACAO"],
        "AUTUADO",
        "cnpj",
        "data_lavra",
        "autos_data",
        roles=("base", "periodo_2019_2023", "periodo_2019_2024"),
    )
    add(
        "to_autos_pontos",
        "TO",
        "NATURATINS",
        "CÓDIGO",
        ["ATIVIDADE"],
        date_field="CÓDIGO",
        date_mode="autos_ano_final",
    )
    add(
        "pa_autos_pontos",
        "PA",
        "SEMAS",
        "Nº_AI",
        ["Motivo___"],
        "Nome___Raz",
        "CPF___CNPJ",
        "Data_lavra",
        rule="detalhado",
        notes=["Prefixo pa-atif- confirmado para o Pará."],
    )
    add(
        "mt_autos_pontos_siga",
        "MT",
        "SEMA",
        "NUMERO_AUT",
        ["DESCRICAO_"],
        "NOME_RAZAO",
        "CPFCNPJ",
        "DATA_DO_AU",
    )
    add(
        "sp_autos_pontos",
        "SP",
        "SEMIL",
        "Numero_Aut",
        ["Tipo_Infra"],
        date_field="Status_Dat",
        date_mode="autos_data",
    )
    add(
        "mt_autos_pontos_fora_siga",
        "MT",
        "SEMA",
        "PROCESSO",
        ["MODELO", "SUBTIPO", "NOME"],
        "AUTOR",
        "CPF_CNPJ",
        "DATA_VENCI",
        "autos_dmy",
        sep="_",
        notes=[
            "ICV confirmou em 08/12/2026 manter DATA_VENCI e conversão d/mm/yyyy para yyyy-mm-dd."
        ],
    )
    add(
        "am_autos_pontos",
        "AM",
        "IPAAM",
        "Nº_AI_ADV",
        ["DESCRIÇÃ"],
        "NOME_DO_IN",
        date_field="DATA_DA_AU",
        rule="restrito",
        cod="Nº_DO_PRO",
    )
    add(
        "go_autos_poligonos",
        "GO",
        "SEMAD",
        Alt("codigo_pro", "codigo"),
        ["categoria"],
        "nome_razao",
        "cpf_cnpj",
        "data_criac",
        points=False,
        cod="codigo_pro",
    )
    add(
        "rr_autos_pontos",
        "RR",
        "CIPA",
        "Auto",
        ["Crime_Ambi"],
        "Nome",
        "cpf_cnpj",
        "Data_autua",
        "autos_dmy",
        rule="restrito",
        notes=[
            "ICV confirmou em 08/12/2026: fonte CIPA/RR; FEMARH no nome é erro de exportação."
        ],
    )
    add(
        "am_autos_poligonos",
        "AM",
        "IPAAM",
        "codigo",
        ["descricao_"],
        "nome_pesso",
        "cpj_cnpj_p",
        "data_lav_1",
        points=False,
    )
    add(
        "ap_autos_pontos",
        "AP",
        "SEMA",
        "Número__1",
        ["Tipo_de_In"],
        date_field="Data_da_La",
        rule="restrito",
        notes=["Limite do Amapá confirmado para os pontos de AP."],
    )
    add(
        "sc_autos_pontos",
        "SC",
        "IMA",
        "aia_numero",
        ["aia_catego"],
        date_field="aia_data",
        date_mode="autos_dmy",
        rule=None,
        notes=["ICV confirmou em 08/12/2026: corrigir UF PB para SC."],
    )
    for key, roles, action in [
        ("br_autos_filtro_poligonos", ("base",), "filtro"),
        ("br_autos_merge_poligonos", ("base", "mg", "mt", "pb", "rr"), "merge"),
        ("br_autos_consolidar_pontos", ("base", "icmbio", "ibama"), "erase"),
    ]:
        add(
            key,
            "BRA",
            "CONSOLIDACAO",
            "src_cd_pro",
            ["descriptio"],
            points=False,
            rule="detalhado" if action == "filtro" else None,
            roles=roles,
        )
        flows[key]["autos_prepared"] = action
        if action == "merge":
            flows[key]["notes"].append(
                "Consolidação poligonal: fornecer GO, MG, MT, PB e RR distintos. Para RR, informe polígonos preparados com uf RR. Não use PB nem buffers de pontos."
            )
    pending = {
        "pr_autos_poligonos": "Confirmar PR: descrição vazia seguida de filtro por descrição eliminaria todos os registros.",
    }
    for name, question in pending.items():
        flows[name]["blocked"] = "Pendente de confirmação do ICV. " + question
    for record in json.loads(
        Path(__file__).with_name("autos_manifest.json").read_text(encoding="utf-8")
    ):
        if record.get("flow") in flows:
            flows[record["flow"]]["script"] = record["name"]
    return flows
