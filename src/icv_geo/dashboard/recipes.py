"""Regras declarativas transcritas dos scripts recebidos. Nunca executa ArcPy/R enviado."""


def branch(key, label, fields, source, process, description, holder=None, tax=None,
           dates=None, prefix=None, erase=None, kml=None, filter_rule=None):
    return dict(key=key, label=label, fields=fields.split(), source=source, process=process,
                description=description, holder=holder, tax=tax, dates=dates or {},
                prefix=prefix, erase=erase, kml=kml, filter_rule=filter_rule)


def recipe(label, uf, script, branches, notes=""):
    return dict(label=label, uf=uf, script=script, branches=branches, notes=notes,
                revision="2026-11-10.2", homologated=False)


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
        "ICV: embargos em pontos de Goiás fora do escopo atual; prioridade aos polígonos."),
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


def public_recipes():
    result = []
    for key, spec in RECIPES.items():
        roles = []
        for b in spec["branches"]:
            roles.append(dict(key=b["key"], label=b["label"], fields=b["fields"], dated=True))
            if b["erase"]:
                roles.append(dict(key=b["erase"], label=b["erase"].replace("_", " ").title(), fields=[], dated=False))
        roles.append(dict(key="limite", label=f"Limite {spec['uf']} — IBGE 2024", fields=[], dated=False))
        result.append(dict(id=key, **spec, roles=roles))
    return result
