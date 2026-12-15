"""Tratamento de entradas sem executar os fluxos ou publicar resultados."""
import shutil
from uuid import uuid4

from .service import fingerprint, inspect_frame, map_fields, now, read_layer, schema_diff


def copy_path(catalog, record, copy):
    return catalog.resolve(f"validation/{record['id']}/{copy['id']}/validada.gpkg")


def compatible(record, copy):
    return all(copy.get(k) == record[k] for k in ("mapping", "encoding"))


def checked_copy(catalog, record):
    copy = record.get("validation_copy")
    if record.get("original") and copy and compatible(record, copy) and copy_path(catalog, record, copy).is_file():
        return copy


def prior_repair(catalog, record):
    """Só reconhece correções comprovadas da própria entrada."""
    original = record.get("original") or {}
    if not original.get("invalid") or original.get("null_empty"):
        return False
    for v in reversed(record["versions"]):
        if not v.get("repair") or not compatible(record, v) or not v.get("path"):
            continue
        summary = v["summary"]
        if any(summary.get(k) for k in ("invalid", "null_empty", "nonfinite", "outside_crs_bounds")):
            continue
        if v.get("workflow"):
            audit = v.get("audit", {})
            if audit.get("quarantined"):
                continue
            roles = {key for key, item in audit.get("inputs", {}).items()
                     if item.get("load_id") == record["id"] and item.get("sha256") == record.get("sha256")
                     and (not item.get("members") or
                          (len(item["members"]) == 1 and not item["members"][0].get("version_id")))}
            from .current_recipes import CURRENT_RECIPES
            role_map = CURRENT_RECIPES.get(v["workflow"], {}).get("role_map", {})
            fixed = {e["input_row"] for e in audit.get("repair_features", [])
                     if e["role"] in roles and (e["stage"] == "entrada"
                         or role_map.get(e["stage"]) == e["role"])}
            if len(fixed) != original["invalid"]:
                continue
        elif (v.get("repaired") != original["invalid"] or summary["records"] != original["records"]
              or summary["polygons"] < original["polygons"]):
            continue
        if catalog.resolve(v["path"]).is_file():
            return True
    return False


def geometry_only(record, diff):
    original = record["original"]
    return (record["stage"] == "original" and original["crs"]
            and not original["outside_crs_bounds"] and not original["nonfinite"]
            and not any(diff[k] for k in ("added", "removed", "changed"))
            and all(w.startswith(("Há geometrias inválidas", "Há geometrias ausentes"))
                    for w in original["warnings"]))


def validation_state(catalog, record, diff):
    original = record.get("original")
    if not original or record.get("error"):
        return "Falha de leitura"
    if record.get("validation_error") or any(diff[k] for k in ("added", "removed", "changed")):
        return "Revisar"
    if not original["warnings"]:
        return "Validada"
    # Alertas de texto, datas, CRS e esquema nunca são liberados por reparo.
    if not geometry_only(record, diff):
        return "Revisar"
    if checked_copy(catalog, record) or prior_repair(catalog, record):
        return "Reparada"
    if original["null_empty"] or original["polygons"] != original["records"]:
        return "Revisar"
    return "Reparável"


def repair_copy(catalog, record, frame, options):
    from .workflows import clean
    data = record["original"]
    missing = data["null_empty"]
    if missing and not options["quarantine"]:
        return
    if data["invalid"] and not options["repair"]:
        return
    if not missing and not data["invalid"]:
        return
    if "_icv_row" in frame.columns:
        raise ValueError("A entrada contém um campo reservado. Revise o mapeamento.")
    frame = frame.reset_index(drop=True)
    frame["_icv_row"] = frame.index
    audit = dict(repaired=0, changed_geometry_types=0, polygon_extractions=0, quarantined=0)
    excluded = []
    points = set(frame.geom_type.dropna()) <= {"Point", "MultiPoint"}
    if not points and not set(frame.geom_type.dropna()) <= {"Polygon", "MultiPolygon"}:
        raise ValueError("Geometrias mistas exigem revisão da fonte.")
    # O caminho comum em camadas grandes só percorre as feições problemáticas.
    problematic = frame.geometry.isna() | frame.geometry.is_empty | ~frame.geometry.is_valid
    fixed = clean(frame.loc[problematic], "base", options, audit, excluded, allow_points=points)
    result = frame.drop(index=[row["input_row"] for row in excluded])
    if len(fixed):
        result.loc[fixed.index, result.geometry.name] = fixed.geometry
    if result.empty:
        raise ValueError("Nenhuma geometria utilizável. Revise a fonte.")
    result = result.drop(columns="_icv_row").to_crs(4674)
    copy = dict(id=uuid4().hex, mapping=record["mapping"], encoding=record["encoding"],
                created=now(), options=options, separated=excluded, repaired=audit["repaired"],
                polygon_parts=audit["polygon_extractions"], records=len(result))
    path = copy_path(catalog, record, copy)
    path.parent.mkdir(parents=True)
    try:
        result.to_file(path, layer="validada", driver="GPKG", index=False)
        saved = read_layer(path)
        summary = inspect_frame(saved)
        if (summary["warnings"] or len(saved) + len(excluded) != len(frame)
                or saved.crs != result.crs or (not points and summary["polygons"] != len(saved))):
            raise ValueError("A cópia não passou na conferência. Revise a entrada.")
        copy["sha256"] = fingerprint(path)
    except Exception:
        shutil.rmtree(path.parent, ignore_errors=True)
        raise
    record["validation_copy"] = copy
    record["events"].append(dict(time=now(), action=(
        f"Cópia validada em SIRGAS 2000 · {audit['repaired']} reparos · {len(excluded)} separados. "
        "Original preservado. O fluxo específico continua separado.")))


def validate_entry(catalog, record, body):
    if record.get("library"):
        raise ValueError("Referência da biblioteca protegida.")
    options = {key: body.get(key) is True for key in ("repair", "polygon_parts", "quarantine")}
    record.pop("validation_error", None)
    try:
        path = catalog.resolve(record["input"])
        if not record.get("sha256") or fingerprint(path) != record["sha256"]:
            raise ValueError("Entrada alterada. Importe novamente como outra carga.")
        frame = read_layer(path, record["encoding"], uf=record["uf"])
        record["original"] = inspect_frame(frame)
    except Exception:
        record.update(original=None, status="Falha de leitura", error="Falha de leitura. Confira o arquivo, a integridade e a codificação.")
    else:
        record.pop("error", None)
        try:
            mapped = map_fields(frame, record["mapping"])
            schema = record["mapped_schema"] = inspect_frame(mapped)["schema"] if record["mapping"] else record["original"]["schema"]
            baseline = catalog.baseline(record["uf"] + ":" + record["source"])
            diff = schema_diff(schema, baseline["schema"] if baseline else None)
            state = validation_state(catalog, record, diff)
            original = record["original"]
            copy = checked_copy(catalog, record)
            if copy and fingerprint(copy_path(catalog, record, copy)) != copy["sha256"]:
                record.pop("validation_copy")
                raise ValueError("Cópia alterada. Execute o reparo novamente a partir do original.")
            if state != "Reparada" and geometry_only(record, diff) and (original["invalid"] or original["null_empty"]):
                repair_copy(catalog, record, mapped, options)
        except Exception as exc:
            record["validation_error"] = str(exc) if isinstance(exc, ValueError) else "Não foi possível validar a cópia. Revise a entrada."
        record["status"] = "Revisar" if record.get("validation_error") or record["original"]["warnings"] else "Validada"
    record["events"].append(dict(time=now(), action=record.get("error") or record.get("validation_error")
                                 or "Revalidação concluída com o mapeamento e a codificação da entrada."))
    catalog.save(record)
