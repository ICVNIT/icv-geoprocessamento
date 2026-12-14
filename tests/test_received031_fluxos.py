"""Testes com dados inventados: rodam os fluxos de ponta a ponta (precisam do geopandas)."""
import geopandas as gpd
import pytest
from shapely.geometry import Polygon, box

from icv_geo.fluxos_v026.fluxos import executar_fluxo

# Pequenos quadrados dentro de Mato Grosso e de Goiás (graus, SIRGAS 2000)
MT = box(-56.10, -15.60, -56.09, -15.59)
GO = box(-49.30, -16.70, -49.29, -16.69)
FORA = box(-30.0, -10.0, -29.99, -9.99)  # no oceano
LACO = Polygon([(-56.2, -15.6), (-56.19, -15.59), (-56.2, -15.59), (-56.19, -15.6)])  # autointerseção


def _grava(tmp_path, nome, dados, geoms):
    caminho = tmp_path / f"{nome}.shp"
    gpd.GeoDataFrame(dados, geometry=geoms, crs="EPSG:4674").to_file(caminho)
    return str(caminho)


def test_ibama_embargos(tmp_path):
    base = _grava(tmp_path, "ibama", {
        "uf": ["MT", "MT", "BA", "MT"],
        "nome_embar": ["A", "B", "C", "D"], "cpf_cnpj_e": ["1", "2", "3", "4"],
        "num_proces": ["10", "20", "30", "40"], "des_tad": ["x", "y", "z", "w"],
        "dat_embarg": ["2019", "2026-06-19", "2030-01-01", "2020-05"],
    }, [MT, LACO, FORA, None])
    executar_fluxo("br_ibama_embargos", {"data_base": "2026-09-01", "base": base}, tmp_path / "saida")
    out = gpd.read_file(tmp_path / "saida" / "br_ibama_embargos_20260901_poligono.shp")
    assert len(out) == 2                      # sem geometria e fora do Brasil saem
    assert set(out.source_cod) == {"mt-emb-010", "mt-emb-120"}
    assert out.embargo_dt.tolist() == ["2019-01-01", "2026-06-19"]  # 19/06/2026 preservada
    assert out.crs.to_epsg() == 4674
    assert (out.embarg_are > 0).all()
    desc = gpd.read_file(tmp_path / "saida" / "logs" / "descartados_br_ibama_embargos.gpkg")
    assert sorted(desc.motivo) == ["fora do limite", "sem geometria"]
    mb = gpd.read_file(tmp_path / "saida" / "mapbiomas" / "br_ibama_embargos_20260901_poligono.shp")
    assert "detentor" not in mb.columns and "cpf_cnpj_d" not in mb.columns


def test_goias_subtrai_desembargos(tmp_path):
    base = _grava(tmp_path, "emb", {
        "nome_razao": ["A", "B"], "cpf_cnpj": ["1", "2"], "codigo_pro": ["7", "8"],
        "categoria": ["c", "d"], "data_criac": ["2020-01-01", "2020-01-01"],
    }, [GO, box(-49.20, -16.70, -49.19, -16.69)])
    gdf = gpd.read_file(base)
    gdf["data_criac"] = gpd.pd.to_datetime(gdf["data_criac"]).dt.date
    gdf.to_file(base)
    desemb = _grava(tmp_path, "desemb", {"id": [1, 2]},
                    [box(-49.30, -16.70, -49.295, -16.69), box(-49.21, -16.71, -49.18, -16.68)])
    executar_fluxo("go_embargos", {"data_base": "2026-09-01", "base": base, "desembargos": desemb},
                   tmp_path / "saida", versao_mapbiomas=False)
    out = gpd.read_file(tmp_path / "saida" / "go_embargos_20260901_poligono.shp")
    assert len(out) == 1                                   # o segundo foi totalmente desembargado
    assert out.embarg_are.iloc[0] == pytest.approx(out.to_crs(
        "+proj=aea +lat_1=-2 +lat_2=-22 +lat_0=-12 +lon_0=-54 +ellps=GRS80").area.iloc[0] / 10000, rel=1e-3)


def test_mt_asvs_filtradas_e_nao_utilizadas(tmp_path):
    base = _grava(tmp_path, "asv", {
        "EMPREENDIM": ["A", "B"], "CPF_CNPJ": ["1", "2"], "PROCESSO": ["11", "22"],
        "MODELO": ["Autorização", "Autorização"], "OBJETIVO": ["Desmate", "Corte de árvores isoladas"],
        "ATIVACAO": [None, None], "VENCIMENTO": [None, None],
    }, [MT, box(-56.08, -15.60, -56.07, -15.59)])
    executar_fluxo("mt_asvs", {"data_base": "2026-09-01", "base": base}, tmp_path / "saida", versao_mapbiomas=False)
    filt = gpd.read_file(tmp_path / "saida" / "mt_asvs_20260901_poligono_filtrada.shp")
    nao = gpd.read_file(tmp_path / "saida" / "mt_asvs_20260901_poligono_nao_utilizadas.shp")
    assert filt.src_cd_pro.tolist() == ["11"] and nao.src_cd_pro.tolist() == ["22"]
    assert filt.source_cod.iloc[0] == "mt-asv-0-11"


def test_pontos_recebem_buffer_de_60m(tmp_path):
    from shapely.geometry import Point
    base = _grava(tmp_path, "pontos", {
        "PROCESSO": ["P1", "P2"], "DESCRICAO_": ["a", "b"], "NOME_AUTUA": ["X", "Y"],
        "DATA_ENTRA": ["10/02/2024", "10/02/2030"],
    }, [Point(-51.20, -30.03), Point(-30.0, -10.0)])  # Porto Alegre e oceano
    executar_fluxo("rs_embargos_ponto", {"data_base": "2026-09-01", "base": base}, tmp_path / "saida",
                   versao_mapbiomas=False)
    out = gpd.read_file(tmp_path / "saida" / "rs_embargos_20260901_ponto.shp")
    assert len(out) == 1
    assert out.geom_type.iloc[0] == "Polygon"
    assert out.buff_raio.iloc[0] == "60 m"
    assert out.embarg_are.iloc[0] == pytest.approx(3.14159 * 60 ** 2 / 10_000, rel=0.01)
    assert out.embargo_dt.iloc[0] == "2024-02-10"
    assert out.source_cod.iloc[0] == "rs-emb-0P1"


def test_varias_camadas_e_filtro(tmp_path):
    # Roraima ASV: filtro AUAS/ASV; duas camadas empilhadas como no Merge
    a = _grava(tmp_path, "rr1", {"n_licenca": ["1"], "tipo_lic": ["ASV"], "nome_imov": ["F"],
                                 "vig_inicia": ["2024-01-02Z"], "vig_fim": ["2027-01-02"]},
               [box(-60.70, 2.80, -60.69, 2.81)])
    b = _grava(tmp_path, "rr2", {"n_licenca": ["2"], "tipo_lic": ["Outorga"], "nome_imov": ["G"],
                                 "vig_inicia": [None], "vig_fim": [None]},
               [box(-60.68, 2.80, -60.67, 2.81)])
    executar_fluxo("rr_asvs", {"data_base": "2026-09-02", "base": [a, b]}, tmp_path / "saida",
                   versao_mapbiomas=False)
    filt = gpd.read_file(tmp_path / "saida" / "rr_asvs_20260902_poligono_filtrada.shp")
    nao = gpd.read_file(tmp_path / "saida" / "rr_asvs_20260902_poligono_nao_utilizadas.shp")
    assert filt.source_cod.tolist() == ["rr-asv-1-1"] and nao.source_cod.tolist() == ["rr-asv-2-2"]
    assert filt.author_dat.iloc[0] == "2024-01-02" and filt.expira_dat.iloc[0] == "2027-01-02"


def test_consolidacao_nacional_de_embargos(tmp_path):
    from icv_geo.fluxos_v026.consolidacao import executar_consolidacao
    from icv_geo.fluxos_v026.fluxos import CAMPOS_EMBARGOS

    def saida(nome, geoms):
        dados = {c: ["x"] * len(geoms) for c in CAMPOS_EMBARGOS if c != "embarg_are"}
        dados["embarg_are"] = [0.0] * len(geoms)
        gpd.GeoDataFrame(dados, geometry=geoms, crs="EPSG:4674").to_file(tmp_path / f"{nome}.shp")

    saida("mt_embargos_20260901_poligono", [box(-56.10, -15.60, -56.08, -15.58),   # metade sob o IBAMA
                                            box(-56.00, -15.60, -55.99, -15.59)])  # todo sob o IBAMA
    saida("go_embargos_20260801_poligono", [GO])                                    # data antiga: ignorada
    saida("go_embargos_20260901_poligono", [GO, box(-49.20, -16.70, -49.19, -16.69)])
    saida("go_embargos_20260901_poligono_nao_utilizadas", [GO])                      # não entra
    saida("br_ibama_embargos_20260901_poligono", [box(-56.09, -15.61, -56.07, -15.57),
                                                  box(-56.01, -15.61, -55.98, -15.58)])
    saida("br_icmbio_embargos_20260901_poligono", [box(-60.0, -10.0, -59.99, -9.99)])
    executar_consolidacao("br_embargos_poligono", {}, tmp_path, versao_mapbiomas=False)
    out = gpd.read_file(tmp_path / "br_embargos_consolidado_20260901_poligono.shp")
    # sem recorte: MT (2) + GO (2, só a data mais recente) + IBAMA (2) + ICMBio (1)
    assert len(out) == 2 + 2 + 2 + 1
    assert not (tmp_path / "logs" / "descartados_br_embargos_poligono.gpkg").exists()


def test_consolidacao_nacional_de_asvs_poligonos(tmp_path):
    """00 - BRASIL ASV - Polígonos: Erase do IBAMA sobre os estados; BA e PI ficam de fora."""
    from icv_geo.fluxos_v026.consolidacao import executar_consolidacao
    from icv_geo.fluxos_v026.fluxos import CAMPOS_ASVS

    def saida(nome, geoms):
        dados = {c: ["x"] * len(geoms) for c in CAMPOS_ASVS if c != "asv_area"}
        dados["asv_area"] = [0.0] * len(geoms)
        gpd.GeoDataFrame(dados, geometry=geoms, crs="EPSG:4674").to_file(tmp_path / f"{nome}.shp")

    saida("mt_asvs_20260901_poligono_filtrada", [box(-56.10, -15.60, -56.08, -15.58),   # metade sob o IBAMA
                                                 box(-56.00, -15.60, -55.99, -15.59)])  # todo sob o IBAMA: sai
    saida("mt_asvs_20260901_poligono_nao_utilizadas", [box(-56.3, -15.6, -56.29, -15.59)])  # não entra
    saida("ba_asvs_20260901_poligono", [box(-40.0, -12.0, -39.99, -11.99)])            # BA: fora do script
    saida("br_asvs_20260901_poligono_filtrada", [box(-56.09, -15.61, -56.07, -15.57),
                                                 box(-56.01, -15.61, -55.98, -15.58)])
    saida("br_asvs_20260901_poligono_nao_aproveitadas", [box(-50.0, -10.0, -49.99, -9.99)])  # não entra
    executar_consolidacao("br_asvs_poligono", {}, tmp_path, versao_mapbiomas=False)
    out = gpd.read_file(tmp_path / "br_asvs_consolidado_20260901_poligono.shp")
    assert len(out) == 1 + 2                       # MT recortado (1) + IBAMA (2)
    assert (out.asv_area > 0).all()                # área recalculada após o Erase
    areas = out.to_crs(5880).area.sort_values()
    # o que sobra do MT (0,01° x 0,02°) é 1/4 do primeiro polígono do IBAMA (0,02° x 0,04°)
    assert abs(areas.iloc[0] / areas.iloc[1] - 0.25) < 0.01


def test_zip_dentro_de_zip_e_coordenada_invalida(tmp_path):
    import zipfile
    from shapely.geometry import Point
    from icv_geo.fluxos_v026 import comum
    # Bahia pontos: um ponto sem coordenada (como nas planilhas convertidas) e um válido
    pasta = tmp_path / "shp"
    pasta.mkdir()
    gpd.GeoDataFrame({"processo": ["1", "2"], "objetivo": ["a", "b"], "dtportaria": ["2024-01-02", None]},
                     geometry=[Point(-38.5, -12.97), Point(float("nan"), float("nan"))],
                     crs="EPSG:4674").to_file(pasta / "ba.shp")
    interno = tmp_path / "interno.zip"
    with zipfile.ZipFile(interno, "w") as z:
        for arq in pasta.iterdir():
            z.write(arq, arq.name)
    externo = tmp_path / "externo.zip"
    with zipfile.ZipFile(externo, "w") as z:   # como as bases de Goiás
        z.write(interno, "abc123.zip")
    assert len(comum.ler_camada(externo)) == 2
    executar_fluxo("ba_asvs_ponto", {"data_base": "2026-03-17", "base": str(externo)}, tmp_path / "saida",
                   versao_mapbiomas=False)
    out = gpd.read_file(tmp_path / "saida" / "ba_asvs_20260317_ponto.shp")
    assert out.src_cd_pro.tolist() == ["1"]
    desc = gpd.read_file(tmp_path / "saida" / "logs" / "descartados_ba_asvs_ponto.gpkg")
    assert desc.motivo.tolist()[0] in ("coordenada inválida", "sem geometria")


def test_source_action_orgao_de_origem(tmp_path, monkeypatch):
    """Camada do IBAMA republicada pelo IPAAM: source estadual, source_action com o órgão de origem."""
    from icv_geo.fluxos_v026 import fluxos
    monkeypatch.setattr(fluxos, "INCLUIR_SOURCE_ACTION", True)
    AM = box(-60.00, -3.10, -59.99, -3.09)
    base = _grava(tmp_path, "ipaam", {"n_termo": ["1"], "des_termo": ["x"], "nom_pessoa": ["A"],
                                      "cpf_cnpj_s": ["1"], "data_termo": ["2020"]}, [AM])
    ibama = _grava(tmp_path, "ibama", {"num_proces": ["2"], "des_tad": ["y"], "nome_embar": ["B"],
                                       "cpf_cnpj_e": ["2"], "dat_embarg": ["2021"]}, [AM])
    executar_fluxo("am_embargos", {"data_base": "2026-09-01", "base": base, "ibama": ibama}, tmp_path / "saida")
    out = gpd.read_file(tmp_path / "saida" / "am_embargos_20260901_poligono.gpkg")
    assert sorted(zip(out.source, out.source_action)) == [("IPAAM/AM", "IBAMA"), ("IPAAM/AM", "IPAAM")]
    assert set(out.jurisdicti) == {"Estadual"}
