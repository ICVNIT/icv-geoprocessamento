"""Sugestões do lote. O TOML fornece metadados, nunca acesso a caminhos locais."""
import json
import tomllib
from collections import defaultdict
from pathlib import Path, PurePosixPath

from .current_recipes import CURRENT_RECIPES
from .source_matching import filename_key


def plan(files, config=""):
    if not isinstance(files, list) or len(files) > 5000 or not all(isinstance(f, str) for f in files):
        raise ValueError("Selecione até 5.000 camadas por lote.")
    if not isinstance(config, str) or len(config) > 1048576:
        raise ValueError("O arquivo TOML deve ter até 1 MB.")
    try:
        settings = tomllib.loads(config.lstrip("\ufeff"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError("Confira a sintaxe do arquivo TOML.") from exc
    known, configured = defaultdict(set), defaultdict(set)
    for row in json.loads(Path(__file__).with_name("source_bindings.json").read_text(encoding="utf8")):
        known[filename_key(row["filename"])].add((row["workflow"], "base", ""))
    for item in json.loads(Path(__file__).with_name("batch_bindings.json").read_text(encoding="utf8")):
        known[filename_key(item["filename"])].add((item["workflow"], item["role"], ""))
    for key, spec in CURRENT_RECIPES.items():
        section = settings.get(spec.get("engine_flow"))
        if not isinstance(section, dict) or spec.get("prepared"):
            continue
        for original, role in spec.get("role_map", {}).items():
            paths = section.get(original, [])
            day = str(section.get("data_base_" + original) or section.get("data_base") or "")
            for path in paths if isinstance(paths, list) else [paths]:
                if isinstance(path, str) and path:
                    configured[filename_key(path)].add((key, role, day))

    def suggest(name):
        stem = filename_key(name)
        candidates = configured.get(stem) or known.get(stem, set())
        if len(candidates) != 1:
            return {}
        key, role, day = next(iter(candidates))
        spec = CURRENT_RECIPES.get(key, {})
        if not spec or spec.get("prepared") or spec.get("monthly") is False or spec.get("blocked"):
            return {}
        return dict(workflow=key, role=role, date=day, configured=stem in configured)

    return [suggest(name) for name in files]


def save_shape(directory, files, limit):
    """Só aceita os componentes de um único SHP selecionado no navegador."""
    parts = {}
    for part in files:
        name = PurePosixPath(part.filename.replace("\\", "/")).name
        suffix = Path(name).suffix.lower()
        if (suffix not in {".shp", ".shx", ".dbf", ".prj", ".cpg"} or suffix in parts
                or ":" in name or Path(name).stem.casefold() != Path(files[0].filename).stem.casefold()):
            raise ValueError("Componentes inválidos ou repetidos no shapefile.")
        parts[suffix] = part
    if not {".shp", ".shx", ".dbf", ".prj"} <= parts.keys():
        raise ValueError("Selecione SHP, SHX, DBF e PRJ com o mesmo nome.")
    stem = PurePosixPath(parts[".shp"].filename.replace("\\", "/")).stem
    for ext, part in parts.items():
        dest = directory / (stem + ext)
        part.save(dest)
        limit -= dest.stat().st_size
        if limit < 0:
            raise ValueError("Shapefile acima de 1 GB.")
    return directory / (stem + ".shp")


def completed_inputs(records):
    """Confere a linhagem salva, inclusive fontes secundárias de cada fluxo."""
    done = {}
    for record in records:
        for version in record["versions"]:
            key = version.get("workflow")
            if not key:
                continue
            for role, source in version.get("audit", {}).get("inputs", {}).items():
                if role in {"limite", "biomas"}:
                    continue
                for member in source.get("members") or [source]:
                    done[key, member.get("load_id")] = record["id"]
    return done


def resume_plan(catalog, data):
    """Recupera as escolhas do CSV local. Os caminhos e os resultados vêm do acervo."""
    import csv
    from datetime import date
    from io import StringIO

    if len(data) > 8 * 1024**2:
        raise ValueError("O resumo CSV ultrapassa 8 MB.")
    try:
        reader = csv.DictReader(StringIO(data.decode("utf-8-sig")), delimiter=";", strict=True)
        header = ["Arquivo", "Fluxo", "Entrada", "Competência", "Obtenção", "Carga", "Carga principal", "Situação"]
        if reader.fieldnames != header:
            raise ValueError("Escolha o resumo CSV baixado em Importar em lote.")
        rows = list(reader)
    except (UnicodeError, csv.Error) as exc:
        raise ValueError("Resumo inválido. Use o CSV original do lote em UTF-8.") from exc
    if not 0 < len(rows) <= 5000 or len({r["Competência"] for r in rows}) != 1:
        raise ValueError("Use um único lote com a mesma competência.")
    records = {r["id"]: r for r in catalog.all() if not r.get("library")}
    done = completed_inputs(records.values())
    from .current_recipes import public_recipes
    specs = {s["label"]: (s["id"], s) for s in public_recipes()
             if s.get("engine_flow") and not s.get("prepared") and not s.get("blocked")
             and s.get("monthly", True)}
    result, seen = [], set()
    for row in rows:
        if None in row or None in row.values():
            raise ValueError("Linha incompleta no resumo do lote.")
        identifier = row["Carga"]
        record = records.get(identifier)
        if (not record or record["stage"] != "original" or record["month"] != row["Competência"]
                or record["source"] != row["Fluxo"] or row["Fluxo"] not in specs or identifier in seen):
            raise ValueError("Há cargas ausentes, repetidas ou incompatíveis. Confira o acervo e o resumo original.")
        seen.add(identifier)
        key, spec = specs[row["Fluxo"]]
        role = row["Entrada"]
        if role not in {r["key"] for r in spec["roles"]} - {"limite", "biomas"} or spec["uf"] != record["uf"]:
            raise ValueError("Entrada incompatível com o fluxo do acervo.")
        day = row["Obtenção"]
        if day:
            date.fromisoformat(day)
        if record.get("collection_date") and record["collection_date"] != day:
            raise ValueError("A data de obtenção mudou desde o relatório. Confira a carga.")
        output = done.get((key, identifier))
        if row["Carga principal"] and not output:
            raise ValueError("Resultado informado pelo CSV não localizado neste acervo.")
        result.append(dict(id=identifier, name=row["Arquivo"], workflow=key, role=role,
                           date=day, done=bool(output), output=output, selected=True,
                           status="Processado · resultado preservado" if output else row["Situação"]))
    return dict(month=rows[0]["Competência"], rows=result)
