import io
import re

import geopandas as gpd
import pytest
from shapely.geometry import box

from icv_geo.dashboard.app import create_app
from icv_geo.dashboard.batch import plan


def test_batch_config_and_bindings():
    rows = plan(["GO/vw_asv_ipe_sga_publico.shp", "sinaflor_proj_externo_merge_a.zip",
                 "A.geojson", "B.gpkg", "outra.shp"], """
[ce_embargos]
a = 'bases/CE/A.geojson'
b = ['B.gpkg']
data_base = "2026-09-01"
data_base_b = "2026-09-02"
""")
    assert [r.get("workflow") for r in rows] == ["go_ipe", "bra_asv", "v026_ce_embargos",
                                                "v026_ce_embargos", None]
    assert rows[2]["role"] == "base" and rows[3]["role"] == "b"
    assert rows[3]["date"] == "2026-09-02"
    assert plan(["x.shp"], "[ce_embargos]\na='x.shp'\nb='x.shp'") == [{}]
    assert plan(["COPAM_Desembargos_Publico.shp"])[0]["role"] == "desembargos"
    assert plan(["asv_antes_processo_siga.kml"])[0]["role"] == "antes"
    assert plan(["TEI_GEFA_DESMATAMENTO_2024.shp"]) == [{}]
    with pytest.raises(ValueError):
        plan([], "[invalid")


def test_batch_upload_shapefile(tmp_path):
    app = create_app(tmp_path / "store")
    client = app.test_client()
    page = client.get("/").text
    assert 'id="new-load"' in page and 'id="batch-open"' in page
    headers = {"X-ICV-Token": re.search('name="icv-token" content="([^"]+)"', page)[1]}
    assert client.post("/api/batch/plan", json={"files": []}).status_code == 403
    assert client.post("/api/batch/plan", json={"files": ["pa_autos_rev.shp"]},
                       headers=headers).json["rows"][0]["workflow"] == "v026_pa_autos_pontos"
    gpd.GeoDataFrame({"id": [1]}, geometry=[box(-49,-16,-48,-15)], crs=4674).to_file(tmp_path/"x.shp")
    data = {"uf":"GO", "source":"Teste", "file":[(io.BytesIO(b"test"), "x.shp")]}
    assert client.post("/api/upload", data=data, headers=headers).status_code == 400
    data["file"] = [(io.BytesIO(p.read_bytes()), p.name) for p in sorted(tmp_path.glob("x.*"), key=lambda p:p.suffix!=".shp")]
    res = client.post("/api/upload", data=data, headers=headers)
    assert res.status_code == 201 and res.json["original"]["records"] == 1

@pytest.mark.parametrize("ext", ["shp","zip"])
def test_pa_ldi_roles(ext):
    names = ["manual","automatizado","sem_sobresicao","sem_sobreposicao"]
    rows = plan([f"PA/LDI_publicacao_{name}.{ext}" for name in names])
    assert {r["workflow"] for r in rows} == {"v026_pa_embargos"}
    assert [r["role"] for r in rows] == ["base","automatizado","sem_sobreposicao","sem_sobreposicao"]


def test_invalid_date_in_manual_layer_preserves_rows(tmp_path):
    import pandas as pd
    from icv_geo.dashboard.service import read_layer, inspect_frame

    path = tmp_path / "LDI_publicacao_manual.shp"
    frame = gpd.GeoDataFrame(
        {"Dat_Depois": ["20250315", "20250401"], "nome": ["Ação", "Pará"]},
        geometry=[box(-50,-4,-49,-3), box(-51,-4,-50,-3)], crs=4674)
    frame.to_file(path, encoding="UTF-8")
    dbf = path.with_suffix(".dbf")
    # Campo DBF de data (D) com 8 bytes e um mês impossível.
    raw = bytearray(dbf.read_bytes())
    header = int.from_bytes(raw[8:10], "little")
    stride = int.from_bytes(raw[10:12], "little")
    width = raw[48]
    raw[43] = ord("D")
    raw[48] = 8
    raw[10:12] = (stride - width + 8).to_bytes(2, "little")
    for offset in (header + stride, header):
        del raw[offset + 9:offset + 1 + width]
    invalid = bytes(raw).replace(b"20250315", b"20252015")
    dbf.write_bytes(invalid)
    result = read_layer(path)
    assert result.nome.tolist() == ["Ação", "Pará"]
    assert pd.isna(result.Dat_Depois.iloc[0])
    assert str(result.Dat_Depois.iloc[1])[:10] == "2025-04-01"
    assert any("Data inválida" in w for w in inspect_frame(result)["warnings"])
    assert dbf.read_bytes() == invalid


@pytest.mark.parametrize("ext", ["shp", "zip"])
def test_mt_lote_completo(ext):
    files = ["AREAS_DESEMBARGADAS_SEMA", "AREAS_DESEMBARGADAS_SIGA_POLIGONO",
             "AREAS_EMBARGADAS_SEMA", "AREA_EMBARGADA_SIGA_POLIGONO"]
    rows = plan([f"Poligonos/MT/{stem}.{ext}" for stem in files])
    assert {row["workflow"] for row in rows} == {"mt_embargo"}
    assert [row["role"] for row in rows] == ["desembargos_sema", "desembargos_siga", "base", "siga"]


def test_batch_resume_checks_catalog_and_skips_previous_versions(tmp_path):
    from icv_geo.dashboard.current_recipes import public_recipes
    from icv_geo.dashboard.service import register

    app = create_app(tmp_path)
    cat = app.config["CATALOG"]
    client = app.test_client()
    html = client.get("/").text
    assert 'id="batch-retry-start"' in html and 'id="batch-restore"' in html
    headers = {"X-ICV-Token": re.search('name="icv-token" content="([^"]+)"', html)[1]}
    flow = next(w for w in public_recipes() if w["id"] == "v026_ac_embargos")
    p = tmp_path / "base.gpkg"
    gpd.GeoDataFrame(geometry=[box(-70,-10,-69,-9)], crs=4674).to_file(p, index=False)
    r = register(cat, p, flow["label"], "AC", "2026-09")
    text = ("Arquivo;Fluxo;Entrada;Competência;Obtenção;Carga;Carga principal;Situação\r\n"
            f"base.zip;{flow['label']};base;2026-09;2026-09-30;{r['id']};;Importado\r\n")

    def restore(data):
        return client.post("/api/batch/resume", data={"file": (io.BytesIO(data.encode("utf-8-sig")),
                           "resumo.csv")}, headers=headers)

    assert client.post("/api/batch/resume").status_code == 403
    assert restore(text.replace(r["id"], "unknown")).status_code == 400
    assert restore(text.replace(";base;", ";limite;")).status_code == 400
    result = restore(text).json["rows"][0]
    assert result["date"] == "2026-09-30" and not result["done"]
    r["versions"].append({"workflow":flow["id"],"audit":{"inputs":{
        "base":{"members":[{"load_id":r["id"]}]}}}})
    cat.save(r)
    assert restore(text).json["rows"][0]["done"]
    response = client.post(f"/api/loads/{r['id']}/workflow-run", headers=headers, json={
        "resume_batch":True, "inputs":{"base":[r["id"]]}, "workflow":flow["id"]})
    assert response.status_code == 400 and "já processado" in response.json["error"]


def test_malformed_ring_is_not_discarded(tmp_path, monkeypatch):
    from shapely.errors import GEOSException
    from icv_geo.dashboard.text_encoding import read_shapefile_utf8

    def reader(path, **kwargs):
        if kwargs.get("on_invalid") != "warn":
            raise GEOSException("IllegalArgumentException: point array must contain 0 or >1 elements")
        return gpd.GeoDataFrame({"id":[1,2]}, geometry=[box(-70,-10,-69,-9),None], crs=4674)
    monkeypatch.setattr(gpd, "read_file", reader)
    result = read_shapefile_utf8(tmp_path / "sample.shp")
    assert list(result.id) == [1,2]
    assert result.attrs["malformed_geometry"] and result.geometry.isna().sum() == 1
