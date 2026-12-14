"""Integração com o histórico, com dados inventados (precisa do geopandas)."""
import geopandas as gpd
from shapely.geometry import box

from icv_geo.fluxos_v026.integracao import executar_integracao

CAMPOS = dict(source="X/MT", uf="MT", src_cd_pro="1", descriptio="d", embargo_dt="2020-01-01", charged_at=" ",
              transparen="Ativa", embarg_are=0.0, jurisdicti="Estadual")


def _grava(tmp_path, nome, cods, geoms, data):
    dados = {k: [v] * len(cods) for k, v in CAMPOS.items()}
    dados.update(source_cod=cods, dat_d_base=[data] * len(cods), detentor=["A"] * len(cods))
    caminho = tmp_path / f"{nome}.shp"
    gpd.GeoDataFrame(dados, geometry=geoms, crs="EPSG:4674").to_file(caminho)
    return str(caminho)


def test_integracao_embargos_poligonos(tmp_path):
    hist = _grava(tmp_path, "hist", ["h1", "h2", "h3"],
                  [box(-56.10, -15.60, -56.09, -15.59),     # totalmente coberto pela base atual: sai
                   box(-56.08, -15.60, -56.06, -15.59),     # metade coberta: fica a outra metade
                   box(-55.00, -15.60, -54.99, -15.59)],    # fora: fica inteiro
                  "2026-09-01")
    atual = _grava(tmp_path, "atual", ["a1"], [box(-56.11, -15.61, -56.07, -15.58)], "2026-11-01")
    executar_integracao("br_embargos_poligono_historico", {"historico": hist, "atual": atual}, tmp_path / "saida")
    out = gpd.read_file(tmp_path / "saida" / "br_embargos_20261101_poligono_com_historico.shp")
    assert sorted(out.source_cod) == ["a1", "h2", "h3"]
    assert "detentor" not in out.columns           # o script mantém só os campos listados
    h2 = out[out.source_cod == "h2"].to_crs(5880).area.iloc[0]
    h3 = out[out.source_cod == "h3"].to_crs(5880).area.iloc[0]
    assert abs(h2 / h3 - 1) < 0.01                  # h2 (2x maior que h3) perdeu a metade coberta
    assert (out.embarg_are > 0).all()               # área recalculada
