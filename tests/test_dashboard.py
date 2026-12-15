import io
import sys
import json
import re
from zipfile import ZipFile

import geopandas as gpd
import pytest
from shapely.geometry import Polygon, box

from icv_geo.dashboard.app import create_app
from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard.service import extract_archive, inspect_frame, map_fields, prepare, register, schema_diff


@pytest.fixture
def dashboard(tmp_path):
    app = create_app(tmp_path / "catalog")
    app.config["TESTING"] = True
    client = app.test_client()
    page = client.get("/")
    token = re.search(r'name="icv-token" content="([^"]+)"', page.text).group(1)
    return app, client, {"X-ICV-Token": token}


def test_collection_date_persists_per_load_without_changing_month(dashboard, polygons):
    app, client, headers = dashboard
    catalog = app.config['CATALOG']
    path = catalog.root/'dates.gpkg'
    polygons.to_file(path, index=False)
    first = register(catalog, path, 'ASVs', 'MT', '2026-09')
    second = register(catalog, path, 'ASVs', 'MT', '2026-10')
    endpoint = f"/api/loads/{first['id']}/collection-date"
    assert client.post(endpoint, json={'collection_date':'2026-09-15'}).status_code == 403
    assert client.post(endpoint, headers=headers, json={'collection_date':'2026-09-15'}).status_code == 200
    restarted = create_app(catalog.root).test_client()
    loads = {r['id']:r for r in restarted.get('/api/loads').json['loads']}
    assert loads[first['id']]['collection_date'] == '2026-09-15'
    assert loads[first['id']]['month'] == '2026-09'
    assert not loads[second['id']].get('collection_date')
    for invalid in ['2026-02-30', '15/09/2026', '20260915', 123]:
        assert client.post(endpoint, headers=headers, json={'collection_date':invalid}).status_code == 400
    assert catalog.get(first['id'])['collection_date'] == '2026-09-15'
    assert client.post(endpoint, headers=headers, json={'collection_date':''}).status_code == 200
    assert catalog.get(first['id'])['collection_date'] is None
    assert catalog.get(first['id'])['month'] == '2026-09'


def test_upload_validation_report_and_prepare(dashboard, polygons, tmp_path):
    app, client, headers = dashboard
    source = tmp_path / "source.gpkg"
    polygons.to_file(source, driver="GPKG", index=False)
    response = client.post("/api/upload", headers=headers, data={
        "source": "ASVs", "uf": "MT", "month": "2026-09",
        "file": (io.BytesIO(source.read_bytes()), "source.gpkg")})
    assert response.status_code == 201
    record = response.json
    assert record["original"]["records"] == 2
    assert record["versions"] == []
    assert "input" not in record
    identifier = record["id"]
    failed = client.post(f"/api/loads/{identifier}/prepare", headers=headers, json={})
    assert failed.status_code == 400
    for _ in range(2):
        r = client.post(f"/api/loads/{identifier}/prepare", headers=headers, json={"acknowledge": True})
        assert r.status_code == 200
    assert len(r.json["versions"]) == 2
    version = r.json["versions"][-1]
    assert version["area_difference_ha"] == pytest.approx(0, abs=1e-6)
    assert version["output_crs"] == "EPSG:4674"
    assert version["summary"]["crs"] == "EPSG:4674"
    assert version["summary"]["polygons"] == 2
    assert client.get(f"/api/loads/{identifier}/output/{version['id']}").status_code == 200
    report = client.get(f"/api/loads/{identifier}/report")
    assert len(json.loads(report.data)["versions"]) == 2
    assert client.get("/api/report.csv?uf=GO").data.count(b"\n") == 1
    assert client.get("/api/report.csv", query_string={"search": record["filename"].upper()}).data.count(b"\n") == 2
    assert client.get("/api/report.csv?search=ausente123").data.count(b"\n") == 1
    # Catálogo persiste quando a aplicação é reiniciada.
    again = Catalog(app.config["CATALOG"].root)
    assert len(again.get(identifier)["versions"]) == 2


def test_csrf_and_host(dashboard):
    _, client, headers = dashboard
    assert client.post("/api/db-check").status_code == 403
    assert client.post("/api/db-check", headers={**headers, "Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/loads", headers={"Host": "evil.example"}).status_code == 400


def test_no_secret_in_errors(dashboard, monkeypatch):
    _, client, headers = dashboard
    monkeypatch.setenv("ICV_DATABASE_URL", "invalid://secret-password")
    response = client.post("/api/db-check", headers=headers)
    assert "secret-password" not in response.text


def test_zip_traversal_and_multi_layers(tmp_path):
    for names in [["../bad.shp"], ["a.shp", "b.shp"], ["C:/bad.shp"]]:
        stream = io.BytesIO()
        with ZipFile(stream, "w") as z:
            for name in names:
                z.writestr(name, b"bad")
        stream.seek(0)
        with pytest.raises(ValueError):
            extract_archive(stream, tmp_path / str(len(names)) / names[0].replace("/", "_").replace(":", "_"))


def test_schema_diff_and_mapping(polygons):
    diff = schema_diff({"new": "str", "id": "str"}, {"old": "str", "id": "int64"})
    assert diff["added"] == ["new"] and diff["removed"] == ["old"]
    assert diff["changed"][0]["field"] == "id"
    with pytest.raises(ValueError):
        map_fields(polygons, {"id": "group"})


def test_area_excludes_invalid_and_counts_polygons():
    frame = gpd.GeoDataFrame(geometry=[box(-55, -15, -54.9, -14.9),
                                     Polygon([(0, 0), (2, 2), (2, 0), (0, 2), (0, 0)]), None], crs=4674)
    result = inspect_frame(frame)
    assert result["records"] == 3 and result["polygons"] == 2
    assert result["invalid"] == 1 and result["null_empty"] == 1
    assert result["area_features"] == 1 and result["area_ha"] > 0
    assert not result["area_complete"]


def test_geographic_bounds():
    frame = gpd.GeoDataFrame(geometry=[box(500000, 8000000, 500100, 8000100)], crs=4326)
    result = inspect_frame(frame)
    assert result["outside_crs_bounds"] == 1
    assert result["area_ha"] is None


def test_baseline_blocks_incompatible_type(tmp_path, polygons):
    cat = Catalog(tmp_path / "catalog")
    path = cat.root / "input.gpkg"
    polygons.to_file(path, index=False)
    record = register(cat, path, "ASV", "MT")
    schema = record["original"]["schema"].copy()
    schema["id"] = "string"
    cat.set_baseline("MT:ASV", {"schema": schema, "load_id": "old"})
    with pytest.raises(ValueError, match="Esquema incompatível"):
        prepare(cat, record)


def test_repair_is_explicit_and_original_preserved(tmp_path):
    cat = Catalog(tmp_path / "catalog")
    p = cat.root / "input.gpkg"
    frame = gpd.GeoDataFrame(geometry=[Polygon([(0,0),(2,2),(2,0),(0,2),(0,0)])], crs=4674)
    frame.to_file(p, index=False)
    original = p.read_bytes()
    record = register(cat, p, "Test", "PI")
    with pytest.raises(ValueError, match="inválidas"):
        prepare(cat, record)
    result = prepare(cat, record, repair=True)
    assert result["versions"][0]["summary"]["invalid"] == 0
    assert p.read_bytes() == original


def test_month_and_baseline_api(dashboard, polygons):
    app, client, headers = dashboard
    cat = app.config["CATALOG"]
    p = cat.root / "test.gpkg"
    polygons.to_file(p, index=False)
    r = register(cat, p, "Test", "MT")
    assert client.post(f"/api/loads/{r['id']}/metadata", headers=headers, json={"month": "2026-13"}).status_code == 400
    assert client.post(f"/api/loads/{r['id']}/baseline", headers=headers, json={}).status_code == 200
    assert client.get("/api/loads").json["loads"][0]["diff"]["baseline"]


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI requer Windows")
def test_connection_configuration_and_no_password_on_disk(dashboard, monkeypatch):
    app, client, headers = dashboard
    seen = []
    class Engine:
        def dispose(self):
            pass
    def engine(url):
        seen.append(url)
        return Engine()
    monkeypatch.setattr("icv_geo.dashboard.app.engine_from_url", engine)
    monkeypatch.setattr("icv_geo.dashboard.app.healthcheck", lambda _: "3.6")
    body = {"host": "localhost", "port": 5432, "database": "icv_test",
            "username": "icv_app", "password": "special@:/?#% senha", "sslmode": "prefer"}
    assert client.post("/api/db-settings", json=body).status_code == 403
    assert client.post("/api/db-check", headers=headers, json=body).status_code == 200
    assert not (app.config["CATALOG"].root / "connection.json").exists()
    response = client.post("/api/db-settings", headers=headers, json=body)
    assert response.status_code == 200 and response.json["configured"]
    assert seen[-1].password == body["password"]
    public = client.get("/api/db-settings")
    assert body["password"] not in public.text and "password" not in public.json["profile"]
    profile = app.config["CATALOG"].root / "connection.json"
    assert "password" not in profile.read_text()
    assert client.post("/api/db-check", headers=headers, json={}).status_code == 200
    assert seen[-1].password == body["password"]
    monkeypatch.delenv("ICV_DATABASE_URL", raising=False)
    restarted = create_app(app.config["CATALOG"].root).test_client().get("/api/db-settings").json
    assert restarted["profile"]["database"] == "icv_test"
    assert restarted["configured"] and restarted["password_saved"]
    assert client.post("/api/db-settings", headers=headers, json={**body, "password": ""}).status_code == 200
    assert seen[-1].password == body["password"]
    assert client.post("/api/db-settings", headers=headers, json={**body, "host": "other", "password": ""}).status_code == 400
    assert client.post("/api/db-forget", headers=headers, json={}).status_code == 200
    forgotten = create_app(app.config["CATALOG"].root).test_client().get("/api/db-settings").json
    assert not forgotten["configured"] and not forgotten["password_saved"]
    assert "protected_secret" not in profile.read_text()


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI requer Windows")
def test_failed_connection_preserves_previous_and_hides_secret(dashboard, monkeypatch):
    _, client, headers = dashboard
    class Engine:
        def dispose(self):
            pass
    monkeypatch.setattr("icv_geo.dashboard.app.engine_from_url", lambda _: Engine())
    monkeypatch.setattr("icv_geo.dashboard.app.healthcheck", lambda _: "3.6")
    body = {"host": "localhost", "port": 5432, "database": "good", "username": "user", "password": "secret"}
    assert client.post("/api/db-settings", headers=headers, json=body).status_code == 200
    def fail(_):
        raise ValueError("secret connection-string")
    monkeypatch.setattr("icv_geo.dashboard.app.healthcheck", fail)
    response = client.post("/api/db-settings", headers=headers, json={**body, "database": "bad"})
    assert response.status_code == 400 and "secret" not in response.text
    assert client.get("/api/db-settings").json["profile"]["database"] == "good"


def test_connection_invalid_fields(dashboard):
    _, client, headers = dashboard
    body = {"host": "localhost", "port": 5432, "database": "db", "username": "user"}
    for patch in [{"port": 70000}, {"port": "abc"}, {"host": ""}, {"sslmode": "invalid"}]:
        assert client.post("/api/db-settings", headers=headers, json={**body, **patch}).status_code == 400


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI requer Windows")
def test_dpapi_roundtrip_and_corruption():
    from icv_geo.dashboard.secrets_windows import protect, unprotect
    secret = "senha-sintetica-á@:/?#%"
    encrypted = protect(secret)
    assert secret not in encrypted
    assert unprotect(encrypted) == secret
    with pytest.raises(ValueError):
        unprotect("invalid!!")


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI requer Windows")
def test_saved_profile_tampering_fails_closed(tmp_path):
    from icv_geo.dashboard.connection import ConnectionSettings
    settings = ConnectionSettings(tmp_path)
    url, profile = settings.candidate({"host": "localhost", "database": "test", "username": "app", "password": "synthetic"})
    settings.apply(url, profile)
    saved = json.loads(settings.path.read_text())
    saved["host"] = "unexpected.example"
    settings.path.write_text(json.dumps(saved))
    restored = ConnectionSettings(tmp_path)
    assert restored.active_url is None and restored.warning
    assert "synthetic" not in json.dumps(restored.public())


def test_old_profile_remains_compatible(tmp_path):
    from icv_geo.dashboard.connection import ConnectionSettings
    (tmp_path / "connection.json").write_text(json.dumps({"host":"localhost","database":"old","username":"app","port":5432,"sslmode":"prefer"}))
    restored = ConnectionSettings(tmp_path)
    assert restored.profile["database"] == "old" and restored.active_url is None
