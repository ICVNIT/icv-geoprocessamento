"""Conversão de datas, uma regra por fonte, transcrita dos blocos de código do ModelBuilder.

Todas as funções devolvem a data no formato AAAA-MM-DD, ou texto vazio quando a data
é ausente ou inválida (o ModelBuilder grava "" nesses casos).

Regra de datas futuras (combinada com o ICV): os cortes fixos dos scripts originais
(ano >= 2027) foram substituídos por uma regra relativa: datas de ação (autorização,
embargo, autuação) posteriores à data-base da coleta ficam vazias. Esse teste é feito
em fluxos.py, depois da conversão.
"""

import re
from datetime import date, datetime

import pandas as pd


def texto(valor):
    """Converte qualquer valor em texto, tratando nulos (None, NaN, NaT) como vazio."""
    if valor is None:
        return ""
    try:
        if pd.isna(valor):
            return ""
    except (TypeError, ValueError):
        pass
    return str(valor)


def _iso(ano, mes, dia):
    return date(int(ano), int(mes), int(dia)).isoformat()


def converter(valor, modo):
    """Converte `valor` segundo a regra `modo` da fonte. Devolve 'AAAA-MM-DD' ou ''."""
    s = texto(valor).strip()
    if not s:
        return ""
    try:
        if modo.startswith('autos_'):
            if modo == 'autos_ano_processo':
                year = s.split('/')[1].split('-')[0]
                return _iso(year, 1, 1) if re.fullmatch(r'\d{4}', year) else ''
            if modo == 'autos_ano_final':
                return _iso(s[-4:], 1, 1) if re.fullmatch(r'\d{4}', s[-4:]) else ''
            if isinstance(valor, date):
                return valor.strftime('%Y-%m-%d')
            value = s.split(' ')[0]
            if modo == 'autos_data' and re.fullmatch(r'\d{4}-\d{1,2}-\d{1,2}', value):
                return date.fromisoformat(value).isoformat()
            return datetime.strptime(value, '%d/%m/%Y').date().isoformat()
        # --- Bases federais (01 - IBAMA ASV, 01 - BR IBAMA/ICMBio embargo) ---
        if modo in ("federal_asv", "federal_embargo"):
            if isinstance(valor, date):
                return valor.strftime("%Y-%m-%d")
            if modo == "federal_embargo":
                # Embargos: só o ano vira AAAA-01-01; ano e mês viram AAAA-MM-01
                if re.fullmatch(r"\d{4}", s):
                    return _iso(s, 1, 1)
                if re.fullmatch(r"\d{4}-\d{1,2}", s):
                    ano, mes = s.split("-")
                    return _iso(ano, mes, 1)
                return date.fromisoformat(s[:10]).isoformat()
            # ASVs do Sinaflor: texto como "2022/11/29 00:00:00+00"
            s = s.split("+")[0].split(".")[0]
            for formato in ("%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d", "%Y-%m-%d"):
                try:
                    return datetime.strptime(s, formato).date().isoformat()
                except ValueError:
                    pass
            return ""

        # --- Espírito Santo: texto dia/mês/ano; datas incompletas ficam vazias ---
        if modo == "es_data":
            from dateutil import parser
            d1 = parser.parse(s, dayfirst=True, default=datetime(2000, 1, 1))
            d2 = parser.parse(s, dayfirst=True, default=datetime(2004, 2, 2))
            if d1.date() != d2.date():  # faltou dia, mês ou ano
                return ""
            return d1.strftime("%Y-%m-%d") if d1.year >= 1980 else ""

        # --- Minas Gerais FEAM: só o ano, extraído do número do processo (xxx/AAAA) ---
        if modo == "mg_ano":
            ano = s.split("/")[-1]
            return f"{ano}-01-01" if len(ano) == 4 and ano.isdigit() else ""

        # --- Minas Gerais IEF: dd/mm/aaaa ou dd/mm/aa ---
        if modo == "mg_ief":
            try:
                dt = datetime.strptime(s, "%d/%m/%Y")
            except ValueError:
                dt = datetime.strptime(s, "%d/%m/%y")
            return dt.strftime("%Y-%m-%d")

        # --- Goiás SGA: "aaaa-mm-dd ..." ou "dd/mm/aaaa ..." ---
        if modo == "go_sga":
            s = s.split(" ")[0]
            if "-" in s:
                ano, mes, dia = s.split("-")
            else:
                dia, mes, ano = s.split("/")
            if len(ano) == 4 and int(ano) >= 1900:
                return _iso(ano, mes, dia)
            return ""

        # --- Campos do tipo data no DBF (lidos como data pelo Python) ---
        if modo in ("data", "data_1980", "mt_autorizacao", "mt_vencimento"):
            if not isinstance(valor, date):
                return ""  # texto não é convertido por suposição
            ano, mes, dia = valor.year, valor.month, valor.day
            if modo == "data_1980" and ano < 1980:
                return ""
            if modo in ("mt_autorizacao", "mt_vencimento") and ano == 1899:
                return ""  # data padrão inválida do ArcGIS
            return _iso(ano, mes, dia)

        # --- Mato Grosso SEMA (DAT_LAVRAT): texto dd/mm/aa, dd-mm-aaaa etc. ---
        if modo == "mt_texto":
            if len(s) == 4 and s.isdigit():
                ano, mes, dia = int(s), 1, 1
            else:
                dd, mm, aa = re.split(r"[/\-_]", s)
                ano = int(aa) if len(aa) == 4 else 2000 + int(aa)
                mes, dia = int(mm) or 1, int(dd) or 1
                if mes > 12:
                    mes, dia = 1, 1
                if dia > 31:
                    dia = 1
            return _iso(ano, mes, dia) if ano >= 1980 else ""

        # --- Mato Grosso SIGA (DATA_ENVIO, DATA_DO_AU): data, aaaa, aaaa-mm ou dd/mm/aaaa ---
        if modo == "mt_siga":
            if isinstance(valor, date):
                ano, mes, dia = valor.year, valor.month, valor.day
            elif len(s) == 4 and s.isdigit():
                ano, mes, dia = int(s), 1, 1
            elif len(s) == 7 and s[4] == "-":
                ano, mes, dia = int(s[:4]), int(s[5:]), 1
            elif "/" in s:
                dd, mm, aa = s.split("/")
                ano = int(aa) if len(aa) != 2 else 2000 + int(aa)
                mes, dia = int(mm), int(dd)
            else:
                return ""
            return _iso(ano, mes, dia) if ano >= 1980 else ""

        # --- Regra geral dos demais estados (format_date, padroniza_data, format_data...) ---
        # Aceita campo de data, AAAA-MM-DD, AAAA/MM/DD, AAAA-MM, AAAA, MM/AAAA e DD/MM/AA(AA),
        # com ou sem hora. "flex_1980" e "flex_1900" indicam o menor ano aceito no script original.
        if modo in ("flex_1980", "flex_1900"):
            return _flex(valor, s, 1980 if modo == "flex_1980" else 1900)

        # --- Bahia (polígonos): só AAAA-MM-DD ---
        if modo == "iso_estrito":
            if isinstance(valor, date):
                return _flex(valor, s, 1900)
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
                return ""
            d = date.fromisoformat(s)
            return d.isoformat() if d.year >= 1900 else ""

        # --- Pará (ASV): campo de data ou DD/MM/AAAA ---
        if modo == "data_ou_br":
            if isinstance(valor, date):
                return valor.strftime("%Y-%m-%d")
            return datetime.strptime(s, "%d/%m/%Y").date().isoformat()

        # --- São Paulo (ASV): ano de referência + data de referência (montar_data) ---
        if modo == "sp_asv":
            return _sp_asv(*valor)

        # --- São Paulo (embargos, Painel Verde): formatar_data(Ano_Refere, Data_Refer) do script
        # "18 - São Paulo - Painel Verde": ano do campo de ano; mês (abreviação em inglês, "01" se
        # desconhecida) e dia do texto de referência, ex. "0231 -Oct 2 12:0" -> AAAA-10-02 ---
        if modo == "sp_painel_verde":
            return _sp_painel_verde(*valor)

        # --- Ceará (polígonos): data, ano-mês ou ano dentro do número do termo ---
        if modo == "ce_termo":
            m = re.search(r"(20\d{2})[-/](\d{2})[-/](\d{2})", s)
            if m:
                try:
                    return _iso(m[1], m[2], m[3])
                except ValueError:
                    pass
            m = re.search(r"(20\d{2})[-/](\d{2})", s)
            if m:
                try:
                    return _iso(m[1], m[2], 1)
                except ValueError:
                    pass
            m = re.search(r"(19|20)\d{2}", s)
            return _iso(m[0], 1, 1) if m else ""

        # --- Ceará (pontos): primeiro ano encontrado no texto, como AAAA-01-01 ---
        if modo == "ano_texto":
            m = re.search(r"(19\d{2}|20\d{2}|21\d{2})", s)
            return f"{m[0]}-01-01" if m and int(m[0]) >= 1980 else ""

        # --- Distrito Federal: campo só com o ano ---
        if modo == "ano":
            s = s.split(".")[0]
            return f"{int(s):04d}-01-01" if s.isdigit() and int(s) >= 1980 else ""

        # --- Amazonas (pontos a): data no início do número do termo, "aa.mm.dd-..." ---
        if modo == "am_termo":
            return datetime.strptime(s.split("-")[0], "%y.%m.%d").date().isoformat()

        if modo == "texto":
            return texto(valor)

        raise ValueError(f"Regra de data desconhecida: {modo}")
    except (ValueError, TypeError, AttributeError, OverflowError, KeyError, IndexError):
        return ""


def _flex(valor, s, ano_minimo):
    if isinstance(valor, (date, pd.Timestamp)):
        ano, mes, dia = valor.year, valor.month, valor.day
    else:
        s = re.sub(r"[Zz]$", "", s).split("T")[0].split(" ")[0]
        if m := re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s):
            ano, mes, dia = m[1], m[2], m[3]
        elif m := re.fullmatch(r"(\d{4})-(\d{1,2})", s):
            ano, mes, dia = m[1], m[2], 1
        elif re.fullmatch(r"\d{4}", s):
            ano, mes, dia = s, 1, 1
        elif m := re.fullmatch(r"(\d{1,2})/(\d{2}|\d{4})", s):
            ano, mes, dia = m[2], m[1], 1
        elif m := re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{2}|\d{4})", s):
            ano, mes, dia = m[3], m[2], m[1]
        else:
            return ""
        ano = int(ano) + (2000 if len(str(ano)) == 2 else 0)
    if int(ano) < ano_minimo:
        return ""
    return _iso(ano, mes, dia)


_MESES = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_MESES.update({m: i for i, m in enumerate("jan fev mar abr mai jun jul ago set out nov dez".split(), 1)})


def _sp_asv(ano, data_ref):
    """montar_data() do script 14 - São Paulo (ASV)."""
    ano = texto(ano).strip().split(".")[0]
    if not ano:
        return ""
    ano = int(ano)
    ref = texto(data_ref).strip()
    if not ref:
        return f"{ano}-01-01"
    if re.fullmatch(r"\d{4}", ref):
        return f"{ref}-01-01"
    if re.fullmatch(r"\d{4}-\d{2}", ref):
        return f"{ref}-01"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", ref):
        return date.fromisoformat(ref).isoformat()
    partes = ref.split("-")
    if len(partes) < 2:
        return ""
    tokens = partes[1].split()
    if len(tokens) < 2:
        return ""
    mes = _MESES[tokens[0][:3].lower()]
    dia = int(tokens[1]) or 1  # dia 0 vira o primeiro dia do mês
    return _iso(ano, mes, dia)


_MESES_EN = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def _sp_painel_verde(ano, data_ref):
    """formatar_data() do script 18 - São Paulo - Painel Verde."""
    ano = texto(ano).strip().split(".")[0]
    ref = texto(data_ref)
    if not ano or not ref.strip():
        return ""
    # O texto de referência vem truncado (ex.: "0115 -Feb 9 12:2" para 15/02/2019): o script lê como
    # "dia" o último dígito do ano, e assim fica aqui, para bater com o ICV. Dia 0 (camada de 2020)
    # vira 01, como na regra de datas do ICV e no script de ASV de SP.
    tokens = ref.split("-")[1].strip().split()
    mes = _MESES_EN.get(tokens[0][:3], 1)
    return _iso(ano, mes, int(tokens[1]) or 1)


def data_r(valor, embargo=False):
    """Datas dos KML do Piauí, como nos scripts R: '18 de Janeiro de 2024', '13 de Maio de 2026 às 08:54'."""
    s = texto(valor).strip()
    if not s:
        return None
    if embargo:
        try:
            return datetime.strptime(s, "%d/%m/%Y")
        except ValueError:
            return None
    for padrao, ordem in [(r"(\d{1,2})/(\d{1,2})/(\d{4})", (3, 2, 1)),
                          (r"(\d{1,2})-(\d{1,2})-(\d{4})", (3, 2, 1)),
                          (r"(\d{4})-(\d{1,2})-(\d{1,2})", (1, 2, 3))]:
        m = re.search(padrao, s)
        if m:
            try:
                return datetime(*(int(m.group(i)) for i in ordem))
            except ValueError:
                return None
    meses = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()
    meses_en = "january february march april may june july august september october november december".split()
    for numero, (pt, en) in enumerate(zip(meses, meses_en), 1):
        m = (re.search(rf"(\d{{1,2}})\s+de\s+{pt}\s+de\s+(\d{{4}})", s, re.I)
             or re.search(rf"(?:{en}|{en[:3]}\.?|{pt})\s+(\d{{1,2}})\s*,?\s*(\d{{4}})", s, re.I))
        if m:
            try:
                return datetime(int(m[2]), numero, int(m[1]))
            except ValueError:
                return None
    return None
