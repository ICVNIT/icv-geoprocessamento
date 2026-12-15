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
