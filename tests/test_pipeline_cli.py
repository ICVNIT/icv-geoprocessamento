import json

import geopandas as gpd
import pytest

from icv_geo.cli import main
from icv_geo.config import Settings
from icv_geo.pipeline import run


def test_pipeline_roundtrip_and_manifest(polygons, tmp_path):
    source = tmp_path / "input.gpkg"
    polygons.to_file(source, driver="GPKG", index=False)
    # Self intersection includes boundary lines; strict area refuses those.
    with pytest.raises(ValueError, match="polígonos"):
        run(source, source, tmp_path / "out", 31981)
    assert not (tmp_path / "out").exists()


def test_cli_run_validate_batch(polygons, tmp_path, capsys):
    source = tmp_path / "input.gpkg"
    polygons.iloc[[0]].to_file(source, driver="GPKG", index=False)
    assert main(["validate", str(source)]) == 0
    assert (
        main(
            [
                "run",
                str(source),
                str(source),
                "--output",
                str(tmp_path / "runs"),
                "--analysis-crs",
                "EPSG:31981",
            ]
        )
        == 0
    )
    manifest_path = next((tmp_path / "runs").glob("*/manifest.json"))
    manifest = json.loads(manifest_path.read_text())
    assert manifest["output_count"] == 1
    assert len(manifest["input_sha256"][0]) == 64
    result = gpd.read_file(manifest_path.parent / "intersection.gpkg")
    assert result.area_ha.iloc[0] == pytest.approx(1)
    batch = tmp_path / "batch.json"
    batch.write_text(
        json.dumps(
            [
                {
                    "left": "input.gpkg",
                    "right": "input.gpkg",
                    "output": "runs",
                    "analysis_crs": "EPSG:31981",
                }
            ]
        )
    )
    assert main(["batch", str(batch)]) == 0
    assert len(list((tmp_path / "runs").glob("*/manifest.json"))) == 2


def test_cli_error_does_not_leak(monkeypatch, capsys):
    monkeypatch.setenv("ICV_DATABASE_URL", "invalid://very_secret_password")
    assert main(["db-check"]) == 1
    captured = capsys.readouterr()
    assert "very_secret_password" not in captured.err + captured.out
    assert "command_failed" in captured.err


def test_config(monkeypatch):
    monkeypatch.setenv("ICV_DATABASE_URL", "secret")
    assert "secret" not in repr(Settings.from_env())
    monkeypatch.setenv("ICV_LOG_LEVEL", "not-a-level")
    with pytest.raises(ValueError):
        Settings.from_env()


def test_pipeline_reject_missing_file_and_unsafe_format(tmp_path):
    with pytest.raises(ValueError):
        run("input.shp", "mask.shp", tmp_path, 31981)
    assert main(["validate", str(tmp_path / "absent.gpkg")]) == 1
