import re
import pytest
from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard.defaults import resolve, configure, apply
from icv_geo.dashboard.app import create_app


def records(tmp_path):
    c = Catalog(tmp_path)
    base = dict(id="base", uf="MG", source="ASVs FEAM", filename="feam.shp", stage="original", events=[])
    limit = dict(id="limit", uf="MG", source="Limite MG IBGE 2024", filename="MG_2024.shp", stage="reference")
    c.save(base)
    c.save(limit)
    return c, base, limit


def test_known_source_automatic_and_mandatory(tmp_path):
    c, base, limit = records(tmp_path)
    assert resolve(c, base) == dict(workflow="mg_feam", limite="ibge2024-MG")
    body = apply(c, base, {})
    assert body == dict(workflow="mg_feam", inputs=dict(base="base", limite="ibge2024-MG"))
    with pytest.raises(ValueError, match="fluxo enviado"):
        apply(c, base, dict(workflow="mg_ief"))
    with pytest.raises(ValueError, match="limite enviado"):
        apply(c, base, dict(inputs=dict(limite="another")))


def test_binding_survives_restart_and_next_month(tmp_path):
    c, base, limit = records(tmp_path)
    base["source"] = "Minha fonte FEAM mensal"
    assert resolve(c, base)["workflow"] is None
    configure(c, base, dict(workflow="mg_feam", limite="limit", confirm_ibge2024=True))
    next_month = dict(base, id="next-month", filename="setembro.shp")
    assert resolve(Catalog(tmp_path), next_month) == dict(workflow="mg_feam", limite="limit")


def test_ambiguous_reference_and_unknown_source_block(tmp_path):
    c, base, limit = records(tmp_path)
    c.save(dict(limit, id="second"))
    assert resolve(c, base)["limite"] == "ibge2024-MG"
    assert apply(c, base, {})["inputs"]["limite"] == "ibge2024-MG"
    configure(c, base, dict(workflow="mg_feam", limite="limit", confirm_ibge2024=True))
    assert resolve(c, base)["limite"] == "limit"
    assert resolve(c, dict(base, source="ASVs FEAM antiga duvidosa"))["workflow"] is None


def test_wrong_state_and_unconfirmed_configuration_block(tmp_path):
    c, base, limit = records(tmp_path)
    with pytest.raises(ValueError):
        configure(c, base, dict(workflow="go_ipe", limite="limit", confirm_ibge2024=True))
    with pytest.raises(ValueError):
        configure(c, base, dict(workflow="mg_feam", limite="limit"))
    c.save(dict(limit, id="other-state", uf="GO"))
    with pytest.raises(ValueError):
        configure(c, base, dict(workflow="mg_feam", limite="other-state", confirm_ibge2024=True))
    assert c.default("ibge2024:MG") is None


def test_api_cannot_bypass_source_flow(tmp_path):
    c, base, limit = records(tmp_path)
    app = create_app(tmp_path)
    client = app.test_client()
    token = re.search(r'name="icv-token" content="([^\"]+)"', client.get('/').text)[1]
    headers = {"X-ICV-Token": token}
    for action in ("workflow-preview", "workflow-run"):
        result = client.post('/api/loads/base/' + action, json=dict(workflow="mg_ief"), headers=headers)
        assert result.status_code == 400
        assert "fluxo enviado" in result.json["error"]
    result = client.post('/api/loads/base/prepare', json=dict(acknowledge=True), headers=headers)
    assert result.status_code == 400
    assert "obrigatório" in result.json["error"]
    assert client.post('/api/loads/base/workflow-defaults', json={}).status_code == 403

    result = client.post('/api/loads/base/publish', json=dict(acknowledge=False), headers=headers)
    assert result.status_code == 400
    assert "Confirme a gravação" in result.json["error"]
