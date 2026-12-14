"""Leitura de coordenadas das planilhas (AM, AP, CE). Não precisa de dados reais."""
import pytest

from icv_geo.fluxos_v026.tabelas import interpretar


@pytest.mark.parametrize("texto, lat, lon", [
    ('09º33\'29,0221"S E 67º20\'46,8185"W', -9.5581, -67.3463),        # AM
    ('LATITUDE: 08°46\'43,67"S, LONGITUDE: 64°11\'33,87"O', -8.7788, -64.1927),
    ('00° 55’ 17,72” N 51° 13’ 49,08” W', 0.9216, -51.2303),            # AP
    ('51° 5\' 44,6" N 0° 2\' 22,53" S', -0.0396, -51.0957),             # latitude e longitude trocadas
    ('00º13’48”164 50º59’59”873', 0.2300, -51.0000),                    # segundos com decimal após "
])
def test_texto_de_coordenadas(texto, lat, lon):
    la, lo, _ = interpretar(texto=texto)
    assert la == pytest.approx(lat, abs=1e-3) and lo == pytest.approx(lon, abs=1e-3)


def test_colunas_decimais_e_correcoes():
    assert interpretar("-4,26", "-38,68")[:2] == pytest.approx((-4.26, -38.68))
    assert interpretar(-8.77, 64.19)[:2] == pytest.approx((-8.77, -64.19))   # longitude sem sinal
    assert interpretar(0.08, 51.04)[2] is True                                # hemisfério não informado
    assert interpretar(texto="NÃO INFORMADO") is None
    assert interpretar(None, -38.6) is None


def test_colunas_lat_centro_long_centr():
    """Planilha de alertas do AM (script b): colunas lat_centro / long_centr em graus, minutos e segundos."""
    import pandas as pd
    from icv_geo.fluxos_v026.tabelas import coordenadas_da_tabela
    t = pd.DataFrame({"codigo_embargo": ["1_IPAAM_EMERG"], "lat_centro": ["3°06'07.2\"S"],
                      "long_centr": ["60°01'30.0\"W"]})
    c, cols = coordenadas_da_tabela(t)
    assert cols[:2] == ("lat_centro", "long_centr")
    assert abs(c.lat[0] + 3.102) < 0.001 and abs(c.lon[0] + 60.025) < 0.001
