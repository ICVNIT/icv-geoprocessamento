import geopandas as gpd
import pytest
from shapely.geometry import box, Point
from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard.current_recipes import CURRENT_RECIPES
from icv_geo.dashboard.library_engine import execute
from icv_geo.dashboard.service import register
from icv_geo.fluxos_v026.fluxos import FLUXOS, nomes_entradas
from icv_geo.fluxos_v026 import comum


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from strings(item)
    elif callable(value):
        for cell in value.__closure__ or ():
            yield from strings(cell.cell_contents)


def setup(catalog, key):
    spec = CURRENT_RECIPES[key]
    flow = FLUXOS[spec["engine_flow"]]
    inputs = {}
    dates = {}
    for i, r in enumerate(flow["ramos"]):
        role = spec["role_map"][r["entrada"]]
        names = set(strings([r["processo"], r["cod"], r["descricao"], r["detentor"], r["cpf"]]))
        for origin, mode in r["datas"].values():
            names.update(strings(origin))
        names.add("uf")
        attrs = {}
        for name in sorted(names):
            if name and name.casefold() not in {c.casefold() for c in attrs}:
                attrs[name] = [f"P{i + 1}-2024"]
        attrs["uf"] = ["MT" if spec["uf"] == "BRA" else spec["uf"]]
        for origin, mode in r["datas"].values():
            for name in strings(origin):
                attrs[name] = ["2024-01-02"]
        if r["kml"] and r["kml"] != "embargo":
            attrs["deten"] = ["Teste"]
        geometry = (
            Point(-49 + i * 0.01, -16)
            if r["pontos"]
            else box(-49 + i * 0.01, -16, -48.999 + i * 0.01, -15.999)
        )
        path = catalog.root / (role + ".gpkg")
        gpd.GeoDataFrame(attrs, geometry=[geometry], crs=4674).to_file(path, index=False)
        record = register(catalog, path, role, spec["uf"])
        inputs[role] = record["id"]
        dates[role] = "2026-09-01"
        if r["apagar"]:
            erole = spec["role_map"][r["apagar"]]
            path = catalog.root / (erole + ".gpkg")
            geom = Point(-48, -15) if r["pontos"] else box(-48, -15, -47.999, -14.999)
            gpd.GeoDataFrame({"id": [1]}, geometry=[geom], crs=4674).to_file(path, index=False)
            inputs[erole] = register(catalog, path, erole, spec["uf"])["id"]
    path = catalog.root / "limite.gpkg"
    gpd.GeoDataFrame({"id": [1]}, geometry=[box(-50, -17, -47, -14)], crs=4674).to_file(
        path, index=False
    )
    inputs["limite"] = register(catalog, path, "limite", spec["uf"], stage="reference")["id"]
    body = dict(
        workflow=key,
        inputs=inputs,
        dates=dates,
        repair=True,
        polygon_parts=True,
        quarantine=True,
        accept_text_warning=True,
        acknowledge=True,
        visual_preview=True,
    )
    return catalog.get(inputs["base"]), body


KEYS = [key for key, spec in CURRENT_RECIPES.items() if spec.get("engine") and not spec.get("stage_kind") and FLUXOS[spec["engine_flow"]]["tema"] != "autos"]


def test_every_received_state_and_federal_flow_is_bound():
    assert len(KEYS) == 52
    assert {CURRENT_RECIPES[k]["engine_flow"] for k in KEYS} == {k for k,v in FLUXOS.items() if v["tema"] != "autos"}
    for key in KEYS:
        spec = CURRENT_RECIPES[key]
        assert set(spec["role_map"]) == set(nomes_entradas(FLUXOS[spec["engine_flow"]]))
        assert list(spec["role_map"].values())[0] == "base"


@pytest.mark.parametrize("key", KEYS)
def test_received_engine_in_desktop_preserves_lineage_and_validates_final_output(tmp_path, key):
    catalog = Catalog(tmp_path)
    primary, body = setup(catalog, key)
    preview = execute(catalog, primary, body, dry_run=True)
    assert not catalog.get(primary["id"])["versions"]
    assert "library_modules_sha256" in preview["audit"]
    assert comum.DESKTOP.get() is None
    result = execute(catalog, primary, body)
    version = result["versions"][-1]
    output = gpd.read_file(catalog.resolve(version["path"]))
    assert output.crs.to_epsg() == 4674
    assert output.is_valid.all() and not output.geometry.isna().any()
    assert version["summary"] == preview["summary"]
    assert not any(c.startswith("_icv") for c in output.columns)
    assert (catalog.resolve(version["path"]).parent / "linhagem.csv").is_file()
    assert primary["sha256"] == catalog.get(primary["id"])["sha256"]
    if CURRENT_RECIPES[key]["points"] and len(output):
        layers = {layer["id"]: layer for layer in preview["map"]["layers"]}
        assert all(
            f["geometry"]["type"] in ("Point", "MultiPoint") for f in layers["original"]["features"]
        )
        assert set(output.geom_type) <= {"Polygon", "MultiPolygon"}


@pytest.mark.parametrize("key", ["mg_feam", "go_ipe", "v026_go_embargos_ponto"])
def test_desktop_uses_received_field_rules_and_spatial_operations(tmp_path, monkeypatch, key):
    from icv_geo.fluxos_v026.fluxos import executar_fluxo

    catalog = Catalog(tmp_path / "catalog")
    primary, body = setup(catalog, key)
    result = execute(catalog, primary, body)
    desktop = gpd.read_file(catalog.resolve(result["versions"][-1]["path"]))
    spec = CURRENT_RECIPES[key]
    cfg = {
        source: str(catalog.resolve(catalog.get(body["inputs"][role])["input"]))
        for source, role in spec["role_map"].items()
    }
    cfg.update(
        {
            "data_base_" + source: body["dates"][role]
            for source, role in spec["role_map"].items()
            if role in body["dates"]
        }
    )
    boundary = gpd.read_file(catalog.resolve(catalog.get(body["inputs"]["limite"])["input"]))
    monkeypatch.setattr(comum, "ler_limite", lambda key: boundary)
    destination = tmp_path / "received-engine"
    executar_fluxo(spec["engine_flow"], cfg, destination, versao_mapbiomas=False)
    direct = gpd.read_file(next(destination.glob("*.gpkg")))
    assert desktop.columns.tolist() == direct.columns.tolist()
    assert len(desktop) == len(direct)
    for field in desktop.columns:
        if field == "geometry":
            assert (
                desktop.geometry.to_crs(comum.ALBERS)
                .symmetric_difference(direct.geometry.to_crs(comum.ALBERS))
                .area.max()
                < 0.01
            )
        elif field in ("embarg_are", "asv_area"):
            assert desktop[field].tolist() == pytest.approx(direct[field].tolist(), abs=1e-6)
        else:
            assert desktop[field].fillna("").tolist() == direct[field].fillna("").tolist()
