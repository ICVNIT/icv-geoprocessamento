"""Pipeline demonstrativo: validar -> reprojetar -> intersectar -> área -> GeoPackage."""

import hashlib
import json
import logging
import platform
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

import geopandas as gpd

from . import vector
from .validation import metric_crs, validate


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(left_path, right_path, output_root, analysis_crs, *, repair_invalid=False):
    metric_crs(analysis_crs)
    inputs = [Path(left_path), Path(right_path)]
    # Arquivos autocontidos: hash não omite sidecars de shapefile.
    if any(p.suffix.lower() not in {".gpkg", ".geojson"} for p in inputs):
        raise ValueError("Pipeline aceita GeoPackage de camada única ou GeoJSON")
    hashes = [digest(p) for p in inputs]
    frames = []
    repair_counts = []
    for path in inputs:
        if len(gpd.list_layers(path)) != 1:
            raise ValueError("Entrada deve ter exatamente uma camada")
        frame = gpd.read_file(path)
        invalid = int((~frame.geometry.is_valid).sum())
        repair_counts.append(invalid if repair_invalid else 0)
        frame = vector.repair(frame) if repair_invalid else validate(frame)
        frames.append(vector.reproject(frame, analysis_crs))
    result = vector.intersection(*frames)
    if result.empty:
        raise ValueError("Interseção vazia; nenhuma saída publicada")
    result = vector.area_hectares(result, analysis_crs)
    if hashes != [digest(p) for p in inputs]:
        raise ValueError("Entrada alterada durante a execução")
    run_id = uuid4().hex
    destination = Path(output_root) / run_id
    destination.mkdir(parents=True, exist_ok=False)
    output = destination / "intersection.gpkg"
    try:
        result.to_file(output, layer="intersection", driver="GPKG", index=False)
        validate(gpd.read_file(output))
        manifest = {
            "status": "completed",
            "run_id": run_id,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "synthetic_or_unhomologated": True,
            "input_sha256": hashes,
            "input_counts": [len(f) for f in frames],
            "repaired_counts": repair_counts,
            "output_count": len(result),
            "analysis_crs_wkt": result.crs.to_wkt(),
            "area_method": "planar_m2 / 10000",
            "output_sha256": digest(output),
            "python": platform.python_version(),
            "versions": {
                p: version(p)
                for p in [
                    "geopandas",
                    "shapely",
                    "pyproj",
                    "pandas",
                    "pyogrio",
                    "icv-geoprocessamento",
                ]
            },
        }
        (destination / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    except Exception:
        (destination / "FAILED").write_text("Saída incompleta; não publicar.", encoding="utf-8")
        raise
    logging.getLogger("icv_geo").info("pipeline_completed")
    return destination
