"""Regressão dos autos: campos próprios, filtros, buffers, rastreabilidade e bloqueios."""

from datetime import date
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point, box

from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard.service import register
from icv_geo.dashboard.current_recipes import CURRENT_RECIPES
from icv_geo.dashboard.library_engine import execute
from icv_geo.fluxos_v026.fluxos import FLUXOS
from icv_geo.fluxos_v026.autos import CAMPOS_AUTOS, filtro, prioridade
from icv_geo.fluxos_v026.datas import converter

AUTOS = {k: v for k, v in FLUXOS.items() if v["tema"] == "autos"}


def fields(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from fields(v)
    elif callable(value):
        for cell in value.__closure__ or ():
            yield from fields(cell.cell_contents)


def setup(catalog, flow):
    spec = CURRENT_RECIPES["v026_" + flow]
    inputs = {}
    dates = {}
    for i, b in enumerate(AUTOS[flow]["ramos"]):
        role = spec["role_map"][b["entrada"]]
        names = set(fields([b["processo"], b["cod"], b["descricao"], b["detentor"], b["cpf"]]))
        for source, _ in b["datas"].values():
            names.update(fields(source))
        attrs = {name: ["TESTE" + str(i)] for name in names}
        attrs["uf"] = ["GO" if spec["uf"] == "BRA" else spec["uf"]]
        for name in fields(b["descricao"]):
            attrs[name] = ["SUPRESSAO DE VEGETACAO"]
        for source, mode in b["datas"].values():
            for name in fields(source):
                attrs[name] = [
                    "123/2024-01"
                    if mode == "autos_ano_processo"
                    else "1232024"
                    if mode == "autos_ano_final"
                    else "02/01/2024"
                ]
        if AUTOS[flow].get("autos_prepared"):
            attrs.update(
                {
                    name: ["SUPRESSAO DE VEGETACAO" if name == "descriptio" else "X" + str(i)]
                    for name in CAMPOS_AUTOS
                }
            )
            attrs["infrac_dat"] = ["2024-01-02"]
            if flow == "br_autos_merge_poligonos":
                attrs["uf"] = ["GO" if role == "base" else role.upper()]
            attrs["aif_area"] = [1.0]
            attrs["source"] = [{"icmbio": "ICMBio/BR", "ibama": "IBAMA/BR"}.get(role, "SEMAD/GO")]
        geom = (
            Point(-49 + i * 0.01, -16)
            if b["pontos"]
            else box(-49 + i * 0.01, -16, -48.999 + i * 0.01, -15.999)
        )
        p = catalog.root / (role + ".gpkg")
        gpd.GeoDataFrame(attrs, geometry=[geom], crs=4674).to_file(p, index=False)
        inputs[role] = register(catalog, p, role, spec["uf"])["id"]
        dates[role] = "2026-09-01"
    p = catalog.root / "limite.gpkg"
    gpd.GeoDataFrame({"id": [1]}, geometry=[box(-50, -17, -47, -14)], crs=4674).to_file(
        p, index=False
    )
    inputs["limite"] = register(catalog, p, "Limite", spec["uf"], stage="reference")["id"]
    return catalog.get(inputs["base"]), dict(
        workflow="v026_" + flow,
        inputs=inputs,
        dates=dates,
        repair=True,
        polygon_parts=True,
        quarantine=True,
        accept_text_warning=True,
        acknowledge=True,
        visual_preview=True,
    )


@pytest.mark.parametrize("flow", [k for k, v in AUTOS.items() if not v.get("blocked")])
def test_autos_in_desktop(tmp_path, flow):
    catalog = Catalog(tmp_path)
    primary, body = setup(catalog, flow)
    preview = execute(catalog, primary, body, dry_run=True)
    result = execute(catalog, primary, body)
    version = result["versions"][-1]
    out = gpd.read_file(catalog.resolve(version["path"]))
    assert len(out) == len(AUTOS[flow]["ramos"])
    assert set(CAMPOS_AUTOS) <= set(out.columns)
    assert not {"embargo_dt", "embarg_are", "asv_area"} & set(out.columns)
    assert out.crs.to_epsg() == 4674 and out.is_valid.all()
    assert (out.aif_area > 0).all()
    if AUTOS[flow]["ramos"][0]["pontos"]:
        assert out.aif_area.iloc[0] == pytest.approx(1.13, rel=0.02)
        assert out.buff_raio.iloc[0] == "60 m"
    assert preview["summary"] == version["summary"]
    assert out.source_cod.is_unique
    if flow == "pa_autos_pontos":
        assert out.source_cod.str.startswith("pa-atif-").all()
    if flow == "ap_autos_pontos":
        assert AUTOS[flow]["limite"] == "AP" and set(out.uf) == {"AP"}
    if flow == "br_autos_merge_poligonos":
        assert set(out.uf) == {"GO", "MG", "MT", "PB", "RR"}
    if flow in {'sc_autos_pontos', 'ms_autos_pontos', 'rr_autos_pontos', 'mt_autos_pontos_fora_siga'}:
        expected = {'sc_autos_pontos': ('SC','IMA/SC'), 'ms_autos_pontos': ('MS','IMASUL/MS'), 'rr_autos_pontos': ('RR','CIPA/RR'), 'mt_autos_pontos_fora_siga': ('MT','SEMA/MT')}[flow]
        assert set(out.uf) == {expected[0]}
        assert set(out.source) == {expected[1]}
        assert set(out.infrac_dat) == {'2024-01-02'}


def test_pr_keeps_blank_descriptions_within_boundary(tmp_path):
    catalog = Catalog(tmp_path)
    _, body = setup(catalog, "pr_autos_poligonos")
    path = tmp_path / "PR_autos_CORRIGIDO_FINAL.gpkg"
    gpd.GeoDataFrame(
        {"num_pol": ["123", "456", "789"]},
        geometry=[box(x, -16, x + 0.01, -15.99) for x in (-49, -48, -40)],
        crs=4674,
    ).to_file(path, index=False)
    primary = register(catalog, path, "Autos PR", "PR")
    body["inputs"]["base"] = primary["id"]
    result = execute(catalog, primary, body)
    out = gpd.read_file(catalog.resolve(result["versions"][-1]["path"]))
    assert len(out) == 2
    assert out.descriptio.fillna("").str.strip().eq("").all()
    assert set(out.uf) == {"PR"}
    assert out.geometry.bounds.maxx.max() < -47


@pytest.mark.parametrize("wrong,reason", [("PB", "campo uf"), ("buffer", "buffers")])
def test_merge_rejects_invalid_rr(tmp_path, wrong, reason):
    catalog = Catalog(tmp_path)
    primary, body = setup(catalog, "br_autos_merge_poligonos")
    frame = gpd.read_file(tmp_path / "rr.gpkg")
    if wrong == "PB":
        frame["uf"] = "PB"
    else:
        frame["buff_raio"] = "60 m"
    path = tmp_path / "invalid_rr.gpkg"
    frame.to_file(path, index=False)
    body["inputs"]["rr"] = register(catalog, path, "rr", "BRA")["id"]
    with pytest.raises(ValueError, match="RR:.*" + reason):
        execute(catalog, primary, body, dry_run=True)


def test_filters_keep_original_differences_and_exclusions():
    frame = pd.DataFrame(
        {
            "descriptio": [
                "SUPRESSAO DE VEGETACAO",
                "SUPRESSAO E TRANSPORTE",
                "DANIFICAR VEICULO",
                "DIFICULTAR REGENERACAO",
                "FAUNA E DESMATAMENTO",
                None,
                "TRANSPORTAR MADEIRA",
                "DESTRUIR VEGETACAO",
            ]
        }
    )
    assert filtro(frame, "geral").tolist() == [True, False, True, True, False, False, False, True]
    assert filtro(frame, "detalhado").tolist() == [
        True,
        False,
        False,
        True,
        False,
        False,
        False,
        True,
    ]


def test_dates_and_priority():
    assert converter("123/2024-01", "autos_ano_processo") == "2024-01-01"
    assert converter("AI2023", "autos_ano_final") == "2023-01-01"
    assert converter("31/02/2024", "autos_dmy") == ""
    assert converter(date(2024, 3, 1), "autos_data") == "2024-03-01"
    f = gpd.GeoDataFrame(
        {"a": ["---", "desmatamento"], "b": ["supressao", "outro"]},
        geometry=[Point(0, 0), Point(1, 1)],
    )
    assert prioridade("a", "b")(f).tolist() == ["supressao", "desmatamento"]


def test_received_manifest_and_pending_inventory():
    folder = Path(__file__).parents[1] / "src/icv_geo/dashboard/script_library"
    inventory = json.loads((folder / "inventory.json").read_text(encoding="utf-8"))
    received = [i for i in inventory if i["theme"] == "Autos de infração"]
    assert len(received) == 25
    assert sum(i["status"] == "empty" for i in received) == 0
    assert [i["workflow"] for i in received if i["status"] == "pending"] == []
    assert len(AUTOS) == 24


def test_autos_filters_report_exclusions_and_future_dates(tmp_path):
    catalog = Catalog(tmp_path)
    primary, body = setup(catalog, "mt_autos_poligonos")
    frame = gpd.read_file(catalog.resolve(primary["input"]))
    frame = pd.concat([frame, frame, frame], ignore_index=True)
    frame["NUMERO_AUT"] = ["A1", "A2", "A3"]
    frame["TIPO"] = ["SUPRESSAO", "SUPRESSAO", "FAUNA"]
    frame["DATA_DO_AU"] = ["2027-01-01", "2024-01-02", "2024-01-02"]
    path = catalog.root / "casos.gpkg"
    frame.to_file(path, index=False)
    primary = register(catalog, path, "Autos MT", "MT")
    body["inputs"]["base"] = primary["id"]
    result = execute(catalog, primary, body)
    out = gpd.read_file(catalog.resolve(result["versions"][-1]["path"]))
    assert len(out) == 2
    assert pd.isna(out.loc[out.src_cd_pro.eq("A1"), "infrac_dat"].iloc[0])
    assert out.loc[out.src_cd_pro.eq("A2"), "infrac_dat"].iloc[0] == "2024-01-02"
    preview = execute(catalog, primary, body, dry_run=True)
    assert preview["future_dates_count"] == 1
    assert preview["exclusions_count"] == 1


def test_autos_association_checks_geometry_and_own_fields():
    from icv_geo.dashboard.source_matching import identify

    record = dict(
        uf="MT",
        stage="original",
        filename="AUTOS_DE_INFRACAO_SIGA_POLIGONO.shp",
        original=dict(
            schema={"NUMERO_AUT": "object", "TIPO": "object", "DATA_DO_AU": "date"},
            geometry_types={"Polygon": 1},
        ),
    )
    assert identify(record)["workflow"] == "v026_mt_autos_poligonos"
    record["original"]["geometry_types"] = {"Point": 1}
    assert identify(record)["workflow"] is None


def test_federal_consolidation_erases_only_state_overlap(tmp_path):
    from icv_geo.fluxos_v026 import comum
    from icv_geo.fluxos_v026.fluxos import executar_fluxo

    # Teste direto com saídas preparadas: o federal prevalece na sobreposição.
    from unittest.mock import patch

    frames = {}
    for role, geom in [
        ("base", box(0, 0, 200, 100)),
        ("icmbio", box(0, 0, 100, 100)),
        ("ibama", box(300, 0, 400, 100)),
    ]:
        attrs = {c: ["x"] for c in CAMPOS_AUTOS}
        attrs["source"] = [{"base": "SEMAD/GO", "icmbio": "ICMBio/BR", "ibama": "IBAMA/BR"}[role]]
        attrs["source_cod"] = [role]
        frames[role] = gpd.GeoDataFrame(attrs, geometry=[geom], crs=comum.ALBERS)
    saved = []
    cfg = {role: role for role in frames}
    cfg["data_base"] = "2026-09-01"
    with (
        patch.object(comum, "ler_camadas", side_effect=lambda role, *a: frames[role].copy()),
        patch.object(
            comum,
            "ler_limite",
            return_value=gpd.GeoDataFrame(geometry=[box(-100, -100, 500, 200)], crs=comum.ALBERS),
        ),
        patch.object(
            comum, "salvar_shapefile", side_effect=lambda frame, *a: saved.append(frame.copy())
        ),
        patch.object(comum, "gravar_descartes"),
    ):
        executar_fluxo("br_autos_consolidar_pontos", cfg, tmp_path, False)
    output = saved[0]
    assert len(output) == 3
    state = output.loc[output.source_cod.eq("base")]
    assert state.geometry.area.iloc[0] == pytest.approx(10000)
    assert state.aif_area.iloc[0] == pytest.approx(1.0)
