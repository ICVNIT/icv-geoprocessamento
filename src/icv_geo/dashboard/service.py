"""Inspeção sem alteração do original, preparação explícita e histórico de versões."""

import hashlib
import io
import json
import re
import shutil
import warnings
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from uuid import uuid4
from zipfile import ZipFile

import geopandas as gpd
import numpy as np

# Proposta cartográfica registrada no Produto 1.1. Não equivale a homologação.
from pyproj import CRS
from pyproj.crs import ProjectedCRS
from pyproj.crs.coordinate_operation import AlbersEqualAreaConversion

# Preserve the proposed parallels, but identify the datum explicitly, not just its ellipsoid.
AREA_CRS = ProjectedCRS(
    name="SIRGAS 2000 / Albers ICV (parâmetros em homologação)",
    geodetic_crs=CRS.from_epsg(4674),
    conversion=AlbersEqualAreaConversion(-2, -22, -12, -54),
).to_wkt()
AREA_LABEL = "Albers / SIRGAS 2000 · reprojeção explícita; parâmetros em homologação"
BIOME_REFERENCE = {"name": "lm_bioma_250", "provider": "IBGE", "year": 2019, "applied": False}
MAX_EXTRACTED_BYTES = 4 * 1024**3
ALLOWED = {".shp", ".shx", ".dbf", ".prj", ".cpg", ".gpkg", ".geojson", ".kml", ".xlsx", ".xls", ".csv"}


def now():
    return datetime.now(timezone.utc).isoformat()


def check_month(value):
    if value and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value):
        raise ValueError("Competência deve ter formato AAAA-MM.")
    return value or None


def extract_archive(stream, destination):
    """Aceita ZIPs aninhados do acervo, limitando expansão e recusando travessia."""
    budget = [0, 0]
    def unpack(handle, target, depth):
        if depth > 2:
            raise ValueError("ZIP com níveis demais.")
        with ZipFile(handle) as archive:
            for member in archive.infolist():
                budget[1] += 1
                budget[0] += member.file_size
                if budget[1] > 250 or budget[0] > MAX_EXTRACTED_BYTES:
                    raise ValueError("ZIP excede limite de 250 arquivos ou 4 GB descompactados.")
                p = PurePosixPath(member.filename.replace("\\", "/"))
                if p.is_absolute() or ".." in p.parts or ":" in member.filename:
                    raise ValueError("ZIP contém caminho não permitido.")
                if (member.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError("Links não permitidos no ZIP.")
                if member.is_dir():
                    continue
                if p.suffix.lower() == ".zip":
                    unpack(io.BytesIO(archive.read(member)), target / p.stem, depth + 1)
                elif p.suffix.lower() in ALLOWED:
                    dest = target.joinpath(*p.parts)
                    if dest.exists():
                        raise ValueError("Arquivos duplicados no ZIP.")
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(member) as src, dest.open("wb") as out:
                        shutil.copyfileobj(src, out)
    unpack(stream, Path(destination), 0)
    candidates = [p for p in Path(destination).rglob("*") if p.suffix.lower() in {".shp", ".gpkg", ".geojson", ".kml", ".xlsx", ".xls", ".csv"}]
    if len(candidates) != 1:
        raise ValueError("Envie exatamente uma camada por ZIP.")
    return candidates[0]


def fingerprint(path):
    paths = sorted(p for p in path.parent.iterdir() if p.stem == path.stem and p.suffix.lower() in ALLOWED) if path.suffix.lower() == ".shp" else [path]
    digest = hashlib.sha256()
    for p in paths:
        digest.update(p.name.encode("utf-8"))
        with p.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
    return digest.hexdigest()


def read_layer(path, encoding="auto", *, uf=None):
    path = Path(path)
    if path.suffix.lower() in {'.xlsx','.xls','.csv'}:
        from ..fluxos_v026 import comum
        boundary = comum.ler_limite(uf) if uf else None
        frame = comum.ler_tabela_pontos(path, path.stem,
            None if encoding == 'auto' else encoding, limite=boundary)
        frame.attrs['table_conversion'] = True
        return frame
    if path.suffix.lower() == ".shp":
        found = {p.suffix.lower() for p in path.parent.iterdir() if p.stem == path.stem}
        if not {".shp", ".shx", ".dbf"} <= found:
            raise ValueError("Shapefile incompleto: exige SHP, SHX e DBF; PRJ para identificar CRS.")
    if encoding not in {"auto", "UTF-8", "ISO-8859-1", "Windows-1252"}:
        raise ValueError("Codificação inválida.")
    if len(gpd.list_layers(path)) != 1:
        raise ValueError("Arquivo deve conter uma única camada.")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        if path.suffix.lower() == '.shp':
            from .text_encoding import read_shapefile_utf8
            frame = read_shapefile_utf8(path, encoding)
        else:
            frame = gpd.read_file(path)
    frame.attrs["reader_warning_count"] = len(caught)
    frame.attrs["reader_adjusted_rings"] = any("winding order" in str(w.message) for w in caught)
    return frame


def inspect_frame(frame):
    geom = frame.geometry
    present = geom.notna() & ~geom.is_empty
    polygon = geom.geom_type.isin(["Polygon", "MultiPolygon"])
    valid = present & geom.is_valid
    bounds_ok = np.isfinite(geom.bounds.to_numpy()).all(axis=1)
    outside = np.zeros(len(frame), dtype=bool)
    if frame.crs and frame.crs.is_geographic:
        bounds = geom.bounds.to_numpy()
        outside = (bounds[:, 0] < -180) | (bounds[:, 2] > 180) | (bounds[:, 1] < -90) | (bounds[:, 3] > 90)
    area_mask = valid & polygon & bounds_ok & ~outside
    area, error = None, None
    if frame.crs is not None and area_mask.any():
        try:
            values = frame.loc[area_mask].to_crs(AREA_CRS).area
            if not np.isfinite(values).all():
                raise ValueError("Transformação produziu área não finita")
            area = float(values.sum() / 10000)
        except Exception:
            error = "Não foi possível calcular área com a projeção de análise."
    schema = {str(c): str(frame[c].dtype) for c in frame.columns if c != geom.name}
    suspicious = 0
    for col in schema:
        if str(frame[col].dtype) in {"object", "str", "string"}:
            suspicious += int(frame[col].astype("string").str.contains(r"Ã[\u0080-\u00bf]|Â[\u0080-\u00bf]|\ufffd", regex=True, na=False).sum())
    n_poly = int(polygon.sum())
    warnings = []
    if frame.attrs.get("invalid_dbf_dates"):
        warnings.append("Data inválida no DBF. Datas impossíveis ficam vazias na leitura. Original preservado.")
    if frame.attrs.get('table_conversion'):
        warnings.append('Planilha convertida em pontos SIRGAS 2000 pela biblioteca 0.3.6. Confira coordenadas, sinais e hemisférios na prévia; colunas e arquivo originais preservados.')
    if frame.empty:
        warnings.append("Camada vazia.")
    if frame.crs is None:
        warnings.append("CRS ausente: não será inferido automaticamente.")
    if int((present & ~geom.is_valid).sum()):
        warnings.append("Há geometrias inválidas no arquivo original.")
    if int((~present).sum()):
        if frame.attrs.get("malformed_geometry"):
            warnings.append("Há geometrias ausentes ou ilegíveis por anéis incompletos. Autorize separar os registros sem geometria utilizável para continuar.")
        else:
            warnings.append("Há geometrias ausentes ou vazias; nenhuma será descartada automaticamente.")
    if int((present & ~bounds_ok).sum()):
        warnings.append("Há limites geométricos não finitos.")
    if outside.any():
        warnings.append("Coordenadas fora dos limites geográficos do CRS declarado. Confira a fonte; não trocar o CRS por suposição.")
    if frame.attrs.get("reader_adjusted_rings"):
        warnings.append("O leitor GDAL ajustou orientação de anéis em memória; arquivo original preservado.")
    encoding_audit = frame.attrs.get('text_encoding')
    if encoding_audit and encoding_audit['damaged_cells']:
        warnings.append(f"Conversão para UTF-8: {encoding_audit['damaged_cells']} textos/campos contêm trechos ilegíveis na codificação escolhida, marcados com �. Consulte text_encoding no relatório; original preservado.")
    if suspicious:
        warnings.append("Possível problema de acentuação. Confira a codificação antes de processar.")
    if error:
        warnings.append(error)
    return {"records": len(frame), "polygons": n_poly,
            "null_empty": int((~present).sum()), "invalid": int((present & ~geom.is_valid).sum()),
            "nonfinite": int((present & ~bounds_ok).sum()), "outside_crs_bounds": int(outside.sum()), "area_ha": area,
            "area_features": int(area_mask.sum()) if area is not None else 0,
            "area_complete": area is not None and int(area_mask.sum()) == n_poly,
            "geometry_types": {str(k): int(v) for k, v in geom.geom_type.value_counts().items()},
            "crs": str(frame.crs) if frame.crs else None, "schema": schema,
            "warnings": warnings, "suspect_text_cells": suspicious, "area_method": AREA_LABEL,
            "text_encoding": encoding_audit}


def schema_diff(current, reference):
    if reference is None:
        return {"baseline": False, "added": [], "removed": [], "changed": []}
    return {"baseline": True, "added": sorted(current.keys() - reference.keys()),
            "removed": sorted(reference.keys() - current.keys()),
            "changed": [{"field": c, "before": reference[c], "after": current[c]}
                        for c in sorted(current.keys() & reference.keys()) if current[c] != reference[c]]}


def map_fields(frame, mapping):
    if not isinstance(mapping, dict) or any(k not in frame.columns or k == frame.geometry.name for k in mapping):
        raise ValueError("Mapeamento contém campo inexistente ou geometria.")
    if any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", v) for v in mapping.values()):
        raise ValueError("Nomes de destino devem usar letras sem acento, números e sublinhado.")
    result = frame.rename(columns=mapping)
    if not result.columns.is_unique or any(v == frame.geometry.name for v in mapping.values()):
        raise ValueError("Mapeamento gera nomes duplicados ou sobrescreve geometria.")
    return result


def register(catalog, path, source, uf, month=None, stage="original", encoding="auto", note="",
             identifier=None, library=False):
    from .boundary_library import SCOPES
    if not source.strip() or len(source) > 100 or uf not in SCOPES:
        raise ValueError("Informe fonte e uma UF brasileira válida.")
    month = check_month(month)
    path = Path(path).resolve()
    if not path.is_relative_to(catalog.root):
        raise ValueError("Arquivo deve ser copiado para o acervo local.")
    record = {"id": identifier or uuid4().hex, "library": library, "source": source.strip(), "uf": uf, "month": month,
              "stage": stage, "filename": path.name, "input": str(path.relative_to(catalog.root)),
              "created": now(), "encoding": encoding, "note": note, "versions": [],
              "mapping": {}, "status": "Aguardando validação", "events": []}
    try:
        record["sha256"] = fingerprint(path)
        record["original"] = inspect_frame(read_layer(path, encoding, uf=uf))
        record["status"] = "Revisar" if record["original"]["warnings"] else "Validada"
        record["events"].append({"time": now(), "action": "Inspeção inicial; original preservado"})
    except Exception as exc:
        record["original"] = None
        record["status"] = "Falha de leitura"
        record["error"] = (str(exc) if isinstance(exc, ValueError) else "Leitura falhou. Confira componentes, codificação e formato.")
    catalog.save(record)
    return record


def revalidate(catalog, record, encoding, mapping):
    frame = read_layer(catalog.resolve(record["input"]), encoding, uf=record["uf"])
    mapped = map_fields(frame, mapping)
    record["original"] = inspect_frame(frame)
    record["mapping"] = mapping
    record.pop("validation_error", None)
    record["encoding"] = encoding
    record["mapped_schema"] = inspect_frame(mapped)["schema"]
    record["status"] = "Revisar" if record["original"]["warnings"] else "Validada"
    record.pop("error", None)
    record["events"].append({"time": now(), "action": "Validação e mapeamento atualizados; versões anteriores preservadas"})
    catalog.save(record)
    return record


def prepare(catalog, record, *, repair=False, rewrite=False):
    path = catalog.resolve(record["input"])
    if fingerprint(path) != record["sha256"]:
        raise ValueError("Entrada alterada desde o cadastro. Importe novamente como outra carga.")
    original = read_layer(path, record["encoding"], uf=record["uf"])
    frame = map_fields(original.copy(), record["mapping"])
    before = inspect_frame(original)
    if not len(frame) or frame.crs is None or before["null_empty"] or before["nonfinite"] or before["outside_crs_bounds"]:
        raise ValueError("Preparação bloqueada: camada vazia, CRS ausente ou geometrias ausentes/não finitas.")
    if before["suspect_text_cells"]:
        raise ValueError("Revise a codificação dos atributos antes da preparação.")
    baseline = catalog.baseline(record["uf"] + ":" + record["source"])
    diff = schema_diff(inspect_frame(frame)["schema"], baseline["schema"] if baseline else None)
    if diff["removed"] or diff["changed"]:
        raise ValueError("Esquema incompatível com a referência. Revise o mapeamento ou aprove uma nova referência.")
    changed_types = 0
    if repair:
        old_types = frame.geom_type.copy()
        frame.geometry = frame.geometry.make_valid()
        changed_types = int((old_types != frame.geom_type).sum())
    if not frame.geometry.is_valid.all():
        raise ValueError("Há geometrias inválidas. Reparo opcional exige escolha explícita.")
    frame = frame.to_crs(epsg=4674)
    after = inspect_frame(frame)
    if after["null_empty"] or after["nonfinite"] or after["invalid"] or after["outside_crs_bounds"]:
        raise ValueError("Reparo gerou geometrias vazias ou não finitas; revise a fonte.")
    # Saída obrigatória em SIRGAS 2000; áreas antes/depois usam Albers.
    version_id = uuid4().hex
    directory = catalog.root / "prepared" / record["id"] / version_id
    directory.mkdir(parents=True, exist_ok=False)
    output = directory / "preparada.gpkg"
    frame.to_file(output, layer="base", driver="GPKG", index=False)
    saved = read_layer(output)
    if len(saved) != len(frame) or saved.crs != frame.crs:
        raise ValueError("A saída gravada não passou na verificação.")
    details = {"id": version_id, "created": now(), "kind": "Preparação técnica — sem regras legadas",
               "path": str(output.relative_to(catalog.root)), "summary": after, "output_crs": "EPSG:4674",
               "before": before, "mapping": record["mapping"].copy(), "encoding": record["encoding"],
               "repair": repair, "rewrite": rewrite, "repaired": before["invalid"] if repair else 0,
               "changed_geometry_types": changed_types, "sha256": fingerprint(output),
               "area_difference_ha": after["area_ha"] - before["area_ha"]
                   if before["area_complete"] and after["area_complete"] else None}
    (directory / "report.json").write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
    record["versions"].append(details)
    record["status"] = "Preparada"
    record["events"].append({"time": now(), "action": "Preparação técnica concluída; regras legadas não executadas"})
    catalog.save(record)
    return record


def public_record(catalog, record):
    from .defaults import resolve
    from .publication_target import target
    result = {k: v for k, v in record.items() if k not in {"input"}}
    result["versions"] = [{k: v for k, v in p.items() if k != "path"} for p in record["versions"]]
    for version in result['versions']:
        version['publication_target'] = target(record, version)
    baseline = catalog.baseline(record["uf"] + ":" + record["source"])
    current = record.get("mapped_schema") or (record.get("original") or {}).get("schema", {})
    result["diff"] = schema_diff(current, baseline["schema"] if baseline else None)
    from .validation import checked_copy, validation_state
    result["validation_state"] = validation_state(catalog, record, result["diff"])
    if not checked_copy(catalog, record):
        result.pop("validation_copy", None)
    result["defaults"] = resolve(catalog, record)
    result["baseline_id"] = baseline["load_id"] if baseline else None
    return result
