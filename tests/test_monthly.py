from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import box

from icv_geo.dashboard.monthly import execute, setup
from icv_geo.fluxos_v026 import comum


def test_monthly_folder(tmp_path):
    root, _, names, month = setup(tmp_path)
    assert len(names) == 59
    assert "br_asvs_poligono_historico" in names
    config = root / "config.toml"
    config.write_text(r"""[geral]
pasta_saida = 'saidas\2026-09'
pasta_bases = 'bases'
[br_ibama_embargos]
data_base = "2026-09-01"
base = 'bases\BR\ibama.shp'
[br_asvs_poligono_historico]
historico = 'bases\historico\br_asvs_*poligono*com_hist*'
""", encoding="utf8")
    folder = root / "bases" / "BR"
    path = folder / "novo.shp"
    frame = gpd.GeoDataFrame(dict(uf=["MT"], nome_embar=["A"], cpf_cnpj_e=["1"],
                                  num_proces=["10"], des_tad=["ação"], dat_embarg=["2019"]),
                             geometry=[box(-56.10, -15.60, -56.09, -15.59)], crs=4674)
    frame.to_file(path, index=False)
    frame.to_file(folder / "ibama.shp", index=False)
    (root / "bases/historico/br_asvs_agosto_poligonos_com_historico_nao_aproveitadas.shp").touch()
    assert execute(tmp_path, month, True)["changes"][0]["nome_padrao"] == "ibama.shp"
    assert path.exists()
    old = comum.PASTA_BASES
    result = execute(tmp_path, month, False)
    assert comum.PASTA_BASES == old
    assert not path.exists()
    assert list((folder / "_anteriores").glob("*.shp"))
    assert [r["status"] for r in result["results"]] == ["ok", "pulado"], result
    from icv_geo.dashboard.catalog import Catalog
    from icv_geo.dashboard.service import public_record
    from icv_geo.dashboard.rounds import choices
    cat = Catalog(tmp_path)
    saved = public_record(cat, cat.get(result["results"][0]["load"]))
    assert saved["versions"][0]["summary"]["records"] == 1
    assert saved["versions"][0]["publication_target"]["theme"] == "embargos"
    refs = [item["ref"] for item in choices(cat, month)]
    assert len(refs) == 1
    report = execute(tmp_path, month, False, selected=refs, action="report")
    assert (Path(report["output"]) / "painel_controle.html").is_file()
    assert len(cat.all()) == 1
    output = Path(result["output"])
    layer = next(output.glob("*.gpkg"))
    assert layer.with_suffix(".shp").exists()
    assert gpd.read_file(layer).crs.to_epsg() == 4674
    assert (output / "painel_controle.html").exists()
    assert list(output.glob("controle_*.xlsx"))
    assert list((output / "logs").glob("padronizacao*.csv"))


def test_monthly_paths(tmp_path):
    root, _, _, month = setup(tmp_path)
    with pytest.raises(ValueError, match="Copie"):
        execute(tmp_path, month, False)
    path = root / "config.toml"
    path.write_text(path.read_text("utf8").replace("bases\\BR\\", "..\\BR\\"), encoding="utf8")
    with pytest.raises(ValueError, match="caminho"):
        setup(tmp_path)

def test_acervo_to_national_and_history(tmp_path):
    import shutil
    from test_library031 import prepared
    from icv_geo.dashboard.catalog import Catalog
    from icv_geo.dashboard.service import fingerprint, now
    from icv_geo.dashboard.rounds import choices
    catalog = Catalog(tmp_path)
    root, _, _, month = setup(tmp_path)
    r = prepared(catalog, "estado", box(-49, -16, -48.99, -15.99), points=True)
    r["uf"] = "AM"
    r["versions"] = [dict(id="v1", created=now(), workflow="v026_am_embargos_ponto_a",
                         path=r["input"], sha256=fingerprint(catalog.resolve(r["input"])),
                         before=r["original"], summary=r["original"], dates={"base":"2026-09-15"})]
    catalog.save(r)
    shutil.copyfile(catalog.resolve(r["input"]),root/"bases/historico/br_embargos_agosto_ponto_com_historico.gpkg")
    refs = [item["ref"] for item in choices(catalog, month)]
    for i in range(2):
        result = execute(tmp_path, month, False, selected=refs, action="history")
        assert [x["status"] for x in result["results"]] == ["ok", "ok", "ok"],result
        assert len(catalog.all()) == 3
        for row in result["results"][1:]:
            saved = catalog.get(row["load"])
            assert len(saved["versions"]) == i+1
            assert saved["uf"] == "BRA"
            assert saved["versions"][-1]["summary"]["records"] == 1
    with pytest.raises(ValueError,match="pertence"):
        execute(tmp_path, "2026-10", False, selected=refs, action="report")


def test_content_recognition():
    from icv_geo.dashboard.source_matching import content_match
    fields = ["uf","nome_embar","cpf_cnpj_e","num_proces","des_tad","dat_embarg"]
    assert content_match("download.shp","BRA",["Polygon"],fields)["workflow"] == "bra_ibama_embargo"
    assert content_match("download.shp","BRA",["Point"],fields) is None

def test_copy_individual_inputs_to_monthly(tmp_path):
    from icv_geo.dashboard.catalog import Catalog
    from icv_geo.dashboard.service import register, now
    from icv_geo.dashboard.rounds import choices
    catalog = Catalog(tmp_path)
    root, _, _, month = setup(tmp_path)
    path = tmp_path / "arquivo_novo.shp"
    frame = gpd.GeoDataFrame(dict(uf=["MT"], nome_embar=["A"], cpf_cnpj_e=["1"],
                                  num_proces=["10"], des_tad=["ação"], dat_embarg=["2019"]),
                             geometry=[box(-56.10, -15.60, -56.09, -15.59)], crs=4674)
    frame.to_file(path, index=False)
    r = register(catalog,path,"IBAMA","BRA",month)
    r["versions"] = [dict(id="v1",created=now(),workflow="bra_ibama_embargo",path=r["input"],
        sha256=r["sha256"],before=r["original"],summary=r["original"],dates={"base":"2026-09-15"},
        audit=dict(inputs=dict(base=dict(load_id=r["id"],sha256=r["sha256"]))))]
    catalog.save(r)
    target = root/"bases/BR/adm_embargos_ibama_a.zip"
    target.write_bytes(b"anterior")
    refs = [item["ref"] for item in choices(catalog, month)]
    result = execute(tmp_path,month,False,selected=refs,action="folders")
    assert result["results"][0]["status"]=="copiado"
    assert path.is_file() and next((target.parent/"_anteriores").glob("*.zip")).read_bytes()==b"anterior"
    from zipfile import ZipFile
    with ZipFile(target) as z:
        assert z.testzip() is None
        assert {".dbf",".shx",".shp",".prj"} <= {Path(n).suffix for n in z.namelist()}
    assert len(comum.ler_camada(target))==1


def test_final_geometry_review_and_repair_are_counted_separately(tmp_path, monkeypatch):
    from shapely.geometry import Polygon, LineString
    monkeypatch.setattr(comum, "RESUMO", {})
    monkeypatch.setattr(comum, "GERAR_GEOPACKAGE", True)
    frame = gpd.GeoDataFrame(
        {"codigo": ["linha", "recuperavel", "sem_area", "intacta"]},
        geometry=[LineString([(1, 1), (2, 2)]),
                  Polygon([(0, 0), (1, 1), (0, 1), (1, 0)]),
                  Polygon([(0, 0), (1, 0), (2, 0)]),
                  box(0, 0, 1, 1)], crs=4674)
    steps = []
    comum.salvar_shapefile(frame, tmp_path, "teste", steps)
    saved = gpd.read_file(tmp_path / "teste.gpkg")
    assert saved.is_valid.all()
    assert saved.codigo.tolist() == ["recuperavel", "intacta"]
    review = gpd.read_file(tmp_path / "logs/revisar_teste.gpkg")
    assert review.codigo.tolist() == ["sem_area"]
    assert steps[0]["corrigidas"] == steps[0]["separados"] == 1
