import re

import geopandas as gpd
import pytest
from shapely.geometry import Polygon, box

from icv_geo.dashboard.app import create_app
from icv_geo.dashboard.service import register

broken = Polygon([(-50,-15),(-49,-14),(-49,-15),(-50,-14),(-50,-15)])


@pytest.fixture
def review(tmp_path):
    app = create_app(tmp_path)
    catalog = app.config["CATALOG"]
    client = app.test_client()
    token = re.search(r'name="icv-token" content="([^"]+)"', client.get("/").text).group(1)

    def load(geometry, text="Exemplo", stage="original", crs=4674):
        p = tmp_path / "dados.gpkg"
        gpd.GeoDataFrame({"nome": [text]*len(geometry)}, geometry=geometry, crs=crs).to_file(p, index=False)
        return register(catalog, p, "Teste", "GO", stage=stage)

    def run(r, **options):
        res = client.post(f"/api/loads/{r['id']}/review", json=options, headers={"X-ICV-Token":token})
        assert res.status_code == 200
        return res.json
    return catalog, client, load, run


def test_review_copy_is_separate_and_reusable(review):
    cat, client, load, run = review
    r = load([broken])
    original = cat.resolve(r["input"]).read_bytes()
    assert run(r)["validation_state"] == "Reparável"
    assert client.post(f"/api/loads/{r['id']}/review", json={}).status_code == 403
    fixed = run(r, repair=True, polygon_parts=True)
    assert fixed["validation_state"] == "Reparada"
    assert fixed["original"]["invalid"] == 1
    assert not fixed["versions"]
    assert client.get(f"/api/loads/{r['id']}/validation-copy").status_code == 200
    assert run(r, repair=True)["validation_copy"] == fixed["validation_copy"]
    assert cat.resolve(r["input"]).read_bytes() == original
    assert client.get("/api/loads").json["loads"][0]["validation_state"] == "Reparada"
    cat.set_baseline("GO:Teste", {"schema":{"ausente":"str"}, "load_id":r["id"]})
    assert run(r, repair=True)["validation_state"] == "Revisar"


def test_separation_needs_opt_in(review):
    cat, client, load, run = review
    r = load([box(-49,-15,-48,-14), None])
    assert "validation_copy" not in run(r, repair=True)
    result = run(r, repair=True, quarantine=True)
    assert result["validation_state"] == "Reparada"
    assert result["validation_copy"]["separated"][0]["input_row"] == 1
    assert result["validation_copy"]["records"] == 1
    assert result["original"]["records"] == 2


@pytest.mark.parametrize("values", [{"text":"incompleto�"}, {"stage":"reference"}, {"crs":None}])
def test_manual_issues_never_cleared(review, values):
    cat, client, load, run = review
    result = run(load([broken], **values), repair=True, polygon_parts=True, quarantine=True)
    assert result["validation_state"] == "Revisar"
    assert "validation_copy" not in result


def test_failed_read_does_not_approve(review):
    cat, client, load, run = review
    r = load([broken])
    cat.resolve(r["input"]).write_bytes(b"changed")
    assert run(r, repair=True)["validation_state"] == "Falha de leitura"
    assert not cat.get(r["id"])["versions"]



def test_mixed_layer_keeps_row_order_and_mapping(review):
    cat, client, load, run = review
    good = box(-49,-15,-48,-14)
    r = load([good, None, broken, good])
    r["mapping"] = {"nome": "origem"}
    cat.save(r)
    result = run(r, repair=True, quarantine=True, polygon_parts=True)
    copy = result["validation_copy"]
    assert copy["repaired"] == 1 and copy["records"] == 3
    assert copy["separated"][0]["input_row"] == 1
    from icv_geo.dashboard.validation import copy_path
    path = copy_path(cat, r, copy)
    saved = gpd.read_file(path)
    assert "origem" in saved and saved.is_valid.all()
    assert saved.geometry.iloc[1].geom_type == "MultiPolygon"
    assert saved.geometry.iloc[0].equals(good)
    assert saved.geometry.iloc[2].equals(good)
    path.write_bytes(b"changed")
    assert run(r, repair=True)["validation_state"] == "Revisar"


def test_disabled_repair_and_extraction(review):
    cat, client, load, run = review
    spike = Polygon([(0,0),(1,0),(2,0),(1,0),(1,1),(0,1),(0,0)])
    r = load([spike])
    assert "validation_copy" not in run(r, repair=False)
    assert "validation_copy" not in run(r, repair=True, polygon_parts=False)
    result = run(r, repair=True, polygon_parts=True)
    assert result["validation_copy"]["polygon_parts"] == 1
