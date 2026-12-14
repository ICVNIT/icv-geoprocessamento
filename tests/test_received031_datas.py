"""Testes das regras de data (não precisam de bibliotecas geográficas)."""
from datetime import datetime

import pandas as pd

from icv_geo.fluxos_v026.datas import converter, data_r


def test_federal_embargo():
    assert converter("2019", "federal_embargo") == "2019-01-01"
    assert converter("2019-5", "federal_embargo") == "2019-05-01"
    assert converter("2019-05-20", "federal_embargo") == "2019-05-20"
    assert converter(None, "federal_embargo") == ""


def test_federal_asv_texto_com_fuso():
    assert converter("2022/11/29 00:00:00+00", "federal_asv") == "2022-11-29"
    assert converter("lixo", "federal_asv") == ""


def test_campos_data_do_dbf():
    assert converter(pd.Timestamp("2015-03-02"), "data") == "2015-03-02"
    assert converter(pd.NaT, "data") == ""
    assert converter(pd.Timestamp("1975-01-01"), "data_1980") == ""
    assert converter(pd.Timestamp("1899-12-30"), "mt_autorizacao") == ""
    assert converter("02/03/2015", "data") == ""  # texto não vira data por suposição


def test_mato_grosso():
    assert converter("05/06/19", "mt_texto") == "2019-06-05"
    assert converter("2018", "mt_texto") == "2018-01-01"
    assert converter("00/00/2010", "mt_texto") == "2010-01-01"
    assert converter("2020-07", "mt_siga") == "2020-07-01"
    assert converter("15/08/2021", "mt_siga") == "2021-08-15"


def test_outros_estados():
    assert converter("2024-02-10 10:00", "go_sga") == "2024-02-10"
    assert converter("10/02/2024", "go_sga") == "2024-02-10"
    assert converter("1234/2019", "mg_ano") == "2019-01-01"
    assert converter("10/02/24", "mg_ief") == "2024-02-10"
    assert converter("10/02/2024", "es_data") == "2024-02-10"
    assert converter("02/2024", "es_data") == ""  # data incompleta


def test_datas_do_kml_piaui():
    assert data_r("18 de Janeiro de 2024") == datetime(2024, 1, 18)
    assert data_r("13 de Maio de 2026 às 08:54") == datetime(2026, 5, 13)
    assert data_r("05/03/2024", embargo=True) == datetime(2024, 3, 5)


def test_regra_geral_demais_estados():
    # format_date / padroniza_data / format_data dos scripts de AC, AM, PA, RO, RR, SP, MG e pontos
    assert converter("2023-05-04", "flex_1980") == "2023-05-04"
    assert converter("04/05/23", "flex_1980") == "2023-05-04"
    assert converter("2023/05/04 10:00:00", "flex_1980") == "2023-05-04"
    assert converter("05/2023", "flex_1980") == "2023-05-01"
    assert converter("2020-07", "flex_1980") == "2020-07-01"
    assert converter("1975", "flex_1980") == ""
    assert converter("2022-01-11T00:00:00Z", "flex_1900") == "2022-01-11"
    assert converter("15/12/2023 16:12:58", "flex_1900") == "2023-12-15"
    assert converter(pd.Timestamp("2021-03-04"), "flex_1900") == "2021-03-04"
    assert converter("1899-12-30", "flex_1900") == ""
    assert converter("30/02/2024", "flex_1980") == ""


def test_regras_especificas_demais_estados():
    assert converter("2020-01-01", "iso_estrito") == "2020-01-01"     # BA polígonos
    assert converter("01/01/2020", "iso_estrito") == ""
    assert converter("04/05/2020", "data_ou_br") == "2020-05-04"      # PA ASV
    assert converter(("2021", "2021 - Mar 0"), "sp_asv") == "2021-03-01"
    assert converter(("2021", ""), "sp_asv") == "2021-01-01"
    assert converter("TE 123/2019-05-02", "ce_termo") == "2019-05-02"  # CE polígonos
    assert converter("AI 45/2018", "ce_termo") == "2018-01-01"
    assert converter("termo 2015", "ano_texto") == "2015-01-01"        # CE pontos
    assert converter("2010", "ano") == "2010-01-01"                    # DF
    assert converter("23.05.02-001", "am_termo") == "2023-05-02"       # AM pontos a


def test_sp_painel_verde():
    from icv_geo.fluxos_v026.datas import converter
    assert converter((2023, "0231 -Oct 2 12:0"), "sp_painel_verde") == "2023-10-02"
    assert converter((2020, "12 3 -Mar 15  9:0"), "sp_painel_verde") == "2020-03-15"
    assert converter((2021, "0001 -Xyz 4  9:0"), "sp_painel_verde") == "2021-01-04"  # mês desconhecido -> 01
    assert converter((2021, ""), "sp_painel_verde") == ""
    assert converter((2020, "0115 -Feb 0 12:2"), "sp_painel_verde") == "2020-02-01"  # dia 0 -> 01
