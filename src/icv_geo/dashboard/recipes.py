"""Regras declarativas transcritas dos scripts recebidos. Nunca executa ArcPy/R enviado."""


def branch(key, label, fields, source, process, description, holder=None, tax=None,
           dates=None, prefix=None, erase=None, kml=None, filter_rule=None):
    return dict(key=key, label=label, fields=fields.split(), source=source, process=process,
                description=description, holder=holder, tax=tax, dates=dates or {},
                prefix=prefix, erase=erase, kml=kml, filter_rule=filter_rule)


def recipe(label, uf, script, branches, notes=""):
    return dict(label=label, uf=uf, script=script, branches=branches, notes=notes,
                revision="2026-11-15.1", homologated=False)


RECIPES = {
    "es_embargo": recipe("ES · Embargos IDAF", "ES", "08 - Espirito Santo.py", [
        branch("base", "Fiscalizações IDAF revisadas", "PROCESSO ITEM SUBITEM IUF_DATA DATA_DA_VI",
               "IDAF/ES", "PROCESSO", ["ITEM", "SUBITEM"], prefix="es-emb-",
               dates={"embargo_dt": ["IUF_DATA", "es_date"], "charged_at": ["DATA_DA_VI", "es_date"]})],
        "Requer fiscalizações_rev e limite ES IBGE 2024. Preparação da base revisada não consta deste script. Datas usam dia primeiro; corte anterior a 1980 preservado, sujeito a confirmação. Ações posteriores à obtenção da base recebem NULL. Datas incompletas ficam vazias e são contadas no relatório para não depender do dia de execução. Identificadores usam a linha original, não o FID temporário do ArcGIS."),
    "go_ipe": recipe("GO · ASVs IPÊ", "GO", "07 - Goiás (tranps. ativa sga ipê - poligono_ASV).py", [
        branch("base", "ASVs IPÊ", "codigosoli tipolicenc descricaoa dataemissa datavalida",
               "SEMAD/GO", "codigosoli", ["tipolicenc", "descricaoa"], prefix="go-asv-",
               dates={"author_dat": ["dataemissa", "object"], "expira_dat": ["datavalida", "object"]})]),
    "go_sga": recipe("GO · ASVs SGA — filtradas e não utilizadas", "GO", "07 - Goiás (transp. ativa sga - poligono_ASV).py", [
        branch("base", "Licenças SGA", "numero_lic nome_tipo dt_abertur dt_valida0",
               "SEMAD/GO", "numero_lic", ["nome_tipo"], prefix="go-asv-", filter_rule="go_sga",
               dates={"author_dat": ["dt_abertur", "go_sga"], "expira_dat": ["dt_valida0", "raw"]})]),
    "go_embargo": recipe("GO · Embargos menos desembargos", "GO", "09 - Goiás_embargo.py", [
        branch("base", "Embargos poligonais", "nome_razao cpf_cnpj codigo_pro categoria data_criac",
               "SEMAD/GO", "codigo_pro", ["categoria"], holder="nome_razao", tax="cpf_cnpj",
               prefix="go-emb-", erase="desembargos",
               dates={"embargo_dt": ["data_criac", "object_1980"]})],
        "Este fluxo atende apenas polígonos. O script de pontos de Goiás foi incluído no inventário de migração e exige implementação própria de buffers e desembargos pontuais; não use pontos nesta entrada."),
    "mt_asv": recipe("MT · ASVs SEMA — filtradas", "MT", "08 - Mato Grosso (transp. ativa pol_ASV - filtradas.py", [
        branch("base", "Autorizações SEMA", "EMPREENDIM CPF_CNPJ PROCESSO MODELO OBJETIVO ATIVACAO VENCIMENTO",
               "SEMA/MT", "PROCESSO", ["MODELO", "OBJETIVO"], holder="EMPREENDIM", tax="CPF_CNPJ",
               prefix="mt-asv-", filter_rule="mt_asv",
               dates={"author_dat": ["ATIVACAO", "mt_author"], "expira_dat": ["VENCIMENTO", "mt_expira"]})],
        "Interpreta a seleção + exclusão do script como remoção das descrições contendo geral ou isolad, sem diferenciar maiúsculas; confirmar essa intenção na homologação. A cópia das não utilizadas é preservada para auditoria."),
    "mt_embargo": recipe("MT · Embargos SEMA + SIGA menos desembargos", "MT", "10 - Mato Grosso_Embargo.py", [
        branch("base", "Embargos SEMA", "NOME cpf_cnpj N_PROCESSO DANO DAT_LAVRAT",
               "SEMA/MT", "N_PROCESSO", ["DANO"], holder="NOME", tax="cpf_cnpj", prefix="mt-emb-",
               erase="desembargos_sema", dates={"embargo_dt": ["DAT_LAVRAT", "mt_text"]}),
        branch("siga", "Embargos SIGA", "nome_razao CPFCNPJ NUMERO_TER DESCRICAO_ DATA_ENVIO DATA_DO_AU",
               "SEMA/MT", "NUMERO_TER", ["DESCRICAO_"], holder="nome_razao", tax="CPFCNPJ", prefix="mt-emb",
               erase="desembargos_siga", dates={"embargo_dt": ["DATA_ENVIO", "mt_date"], "charged_at": ["DATA_DO_AU", "mt_date"]})]),
    "pi_asv": recipe("PI · ASVs SIGA + anteriores ao SIGA", "PI", "11 - Piauí_ASV.py", [
        branch("base", "ASVs SIGA (KML ou revisada)", "deten Numero_da_ Data_da_Em Valida_ate",
               "SEMAR/PI", "Numero_da_", [], holder="deten", prefix="pi-asv-", kml="siga",
               dates={"author_dat": ["Data_da_Em", "object"], "expira_dat": ["Valida_ate", "object"]}),
        branch("antes", "ASVs anteriores ao SIGA (KML ou revisada)", "deten Numero_da_ Data_da_Em Valida_ate",
               "SEMAR/PI", "Numero_da_", [], holder="deten", prefix="pi-asv-", kml="antes",
               dates={"author_dat": ["Data_da_Em", "object"], "expira_dat": ["Valida_ate", "object"]})],
        "KML: extração conforme os scripts R. Detentor_d → deten é uma adaptação explícita entre as etapas R e ArcPy; fica registrada no relatório."),
    "pi_embargo": recipe("PI · Embargos", "PI", "13 - Piauí_embargos.py", [
        branch("base", "Embargos (KML ou revisada)", "autuado Num_auto Descricao Data_Reg",
               "SEMAR/PI", "Num_auto", ["Descricao"], holder="autuado", prefix="pi-emb-", kml="embargo",
               dates={"embargo_dt": ["Data_Reg", "object"]})]),
    "mg_ief": recipe("MG · ASVs IEF", "MG", "06 - Minas Gerais (transp. ativa pol_a).py", [
        branch("base", "ASVs IEF", "n_processo modalidade data_publi", "IEF/MG", "n_processo",
               ["modalidade"], prefix="mg-asv-", dates={"author_dat": ["data_publi", "mg_ief"]})]),
    "mg_feam": recipe("MG · ASVs FEAM", "MG", "06 - Minas Gerais (transp. ativa pol_b).py / pol_c.py", [
        branch("base", "ASVs FEAM", "n_proc_lic modalidade", "IEF/MG", "n_proc_lic",
               ["modalidade"], prefix="mg-asv-", dates={"author_dat": ["n_proc_lic", "mg_year"]})],
        "Os scripts b/c usam source=IEF/MG mesmo na base FEAM. Esse valor foi preservado e precisa de confirmação. Diferem na data-base, que agora é informada pelo operador. Não foi recebido fluxo de embargos MG."),
}


RECIPES.update({
    "bra_asv": recipe("BRA · ASVs IBAMA/PAMGIA — preparação", "BRA", "01 - IBAMA_ASV_Pamgia.py", [
        branch("base", "ASVs IBAMA/PAMGIA", "uf nm_detento nu_cpf_cnp nu_autoriz tipo_ativi dt_valid_i dt_valid_f",
               "IBAMA/BR", "nu_autoriz", ["tipo_ativi"], holder="nm_detento", tax="nu_cpf_cnp", prefix="-asv-",
               dates={"author_dat": ["dt_valid_i", "federal_asv"], "expira_dat": ["dt_valid_f", "federal_asv"]})],
        "Preparação da base bruta. A filtragem por processos e Caatinga é uma etapa posterior, sobre a saída preparada. Usa o limite nacional IBGE 2024 da biblioteca automaticamente."),
    "bra_ibama_embargo": recipe("BRA · Embargos IBAMA/PAMGIA", "BRA", "01 - BR IBAMA_embargo_Pamgia.py", [
        branch("base", "Embargos IBAMA/PAMGIA", "uf nome_embar cpf_cnpj_e num_proces des_tad dat_embarg",
               "IBAMA/BR", "num_proces", ["des_tad"], holder="nome_embar", tax="cpf_cnpj_e", prefix="-emb-",
               dates={"embargo_dt": ["dat_embarg", "federal_embargo"]})]),
    "bra_icmbio_embargo": recipe("BRA · Embargos ICMBio", "BRA", "01 - BR ICMBio_embargo.py", [
        branch("base", "Embargos ICMBio", "uf autuado cpf_cnpj processo desc_infra data",
               "ICMBio/BR", "processo", ["desc_infra"], holder="autuado", tax="cpf_cnpj", prefix="-emb-",
               dates={"embargo_dt": ["data", "federal_embargo"]})]),
})
for key, label, script in [
    ("bra_asv_filtered", "BRA · ASVs preparadas — filtradas", "00 - BRASIL ASV (Filtrada).py"),
    ("bra_asv_unused", "BRA · ASVs preparadas — não aproveitadas", "00 - BRASIL ASV (Bases não aproveitadas).py"),
]:
    RECIPES[key] = recipe(label, "BRA", script, [branch("base", "ASVs IBAMA já preparadas",
        "uf source_cod src_cd_pro descriptio asv_area", "IBAMA/BR", "src_cd_pro", ["descriptio"], prefix="-asv-")],
        "Entrada: saída preparada do IBAMA, com campos padronizados. Requer lm_bioma_250 — IBGE 2019, com campo Bioma. Seleção por interseção com Caatinga, sem recortar polígonos. As duas seleções legadas não são necessariamente complementares; podem compartilhar registros. Não consolide as saídas sem revisão.")
    RECIPES[key]["biomes"] = True


def public_recipes(registry=None):
    result = []
    for key, spec in (RECIPES if registry is None else registry).items():
        roles = []
        for b in spec["branches"]:
            roles.append(dict(key=b["key"], label=b["label"], fields=b["fields"], dated=not spec.get("biomes", False) and not spec.get("stage_kind"), optional=b.get("optional",False), multiple=b.get("multiple",False)))
            if b["erase"]:
                roles.append(dict(key=b["erase"], label=b["erase"].replace("_", " ").title(), fields=[], dated=False))
        if spec.get("biomes"):
            roles.append(dict(key="biomas", label="lm_bioma_250 — IBGE 2019", fields=["Bioma"], dated=False))
        else:
            roles.append(dict(key="limite", label=f"Limite {spec['uf']} — IBGE 2024", fields=[], dated=False))
        result.append(dict(id=key, **spec, roles=roles))
    return result
