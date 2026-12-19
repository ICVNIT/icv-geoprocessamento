"""Resultados do acervo e da rotina por pastas usam as mesmas versões."""
import json
import logging
import shutil
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from ..fluxos_v026 import cli, comum
from .current_recipes import CURRENT_RECIPES
from .progress import report
from .service import fingerprint, inspect_frame, now, read_layer
from .workflows import combined_before

KEYS = {s["engine_flow"]: k for k, s in CURRENT_RECIPES.items() if s.get("engine_flow")}


def candidates(catalog, month):
    for record in catalog.all():
        if record.get("month") != month or record.get("library"):
            continue
        for version in reversed(record["versions"]):
            key = version.get("workflow")
            spec = CURRENT_RECIPES.get(key, {})
            if spec.get("theme") not in ("ASVs", "Embargos") or spec.get("stage_kind") or spec.get("monthly") is False:
                continue
            if spec.get("engine_flow") not in cli.FLUXOS:
                continue
            yield record, version, spec


def choices(catalog, month):
    return [dict(ref=r["id"]+"@"+v["id"], label=s["label"], filename=r["filename"],
                 flow=s["engine_flow"], created=v["created"], records=v["summary"]["records"])
            for r, v, s in candidates(catalog, month)]


def plan(catalog, month, selected, action):
    if not isinstance(selected, list) or not selected or not all(isinstance(x, str) for x in selected):
        raise ValueError("Selecione os resultados do mês.")
    refs = set(selected)
    groups, rows, seen = {}, [], set()
    for r, v, spec in candidates(catalog, month):
        ref = r["id"]+"@"+v["id"]
        if ref not in refs:
            continue
        refs.remove(ref)
        name = spec["engine_flow"]
        if name in seen:
            raise ValueError("Escolha uma única versão por fluxo. Confira " + spec["label"])
        seen.add(name)
        f = cli.FLUXOS[name]
        geo = "ponto" if spec["points"] else "poligono"
        national = "br_" + f["tema"] + "_" + geo
        group = groups.setdefault(national, {})
        path = catalog.resolve(v["path"])
        if not path.is_file() or fingerprint(path) != v["sha256"]:
            raise ValueError("Versão ausente ou alterada. Confira " + spec["label"])
        day = v.get("dates", {}).get("base") or r.get("collection_date") or ""
        suffix = f.get("sufixo", "")
        signature = (f["saida"], suffix)
        if signature in group:
            raise ValueError("Duas versões produzem a mesma saída. Revise " + spec["label"])
        group[signature] = ((day or month+"-01").replace("-", ""), path)
        rows.append(dict(nome=name, **cli._info(name, {"data_base": day}), status="ok", erro="",
                         resumo=dict(entradas=[dict(arquivo=r["filename"], registros=v["before"]["records"])],
                                     saidas=[dict(arquivo=f["saida"]+".gpkg", registros=v["summary"]["records"],
                                                  area_ha=v["summary"]["area_ha"])], descartes={})))
    if refs:
        raise ValueError("Uma versão não pertence ao mês ou não está mais disponível.")
    names = [] if action == "report" else list(groups)
    if action == "history":
        names.extend(n for n, cfg in cli.INTEGRACOES.items() if cfg["consolidacao"] in groups)
    return groups, rows, names


def observe(frame, role):
    comum.RESUMO.setdefault("inspecoes", []).append((role, inspect_frame(frame)))


def archive(catalog, row, output, month, refs):
    if row["status"] != "ok":
        return
    name = row["nome"]
    key = KEYS[name]
    spec = CURRENT_RECIPES[key]
    summary = row["resumo"]
    main = next((x for x in summary["saidas"] if "_nao_" not in x["arquivo"]), None)
    if not main:
        row["erro"] = "Sem saída principal. Confira os descartes."
        row["status"] = "sem saída"
        return
    file = output / main["arquivo"]
    gpkg = file.with_suffix(".gpkg")
    report("Registrando no acervo · " + spec["label"])
    frame = read_layer(gpkg)
    after = inspect_frame(frame)
    if frame.crs.to_epsg() != 4674 or len(frame) != main["registros"] or any(
            after[k] for k in ("invalid", "nonfinite", "null_empty")):
        raise ValueError(f"CRS {frame.crs.to_epsg()}, registros {len(frame)}/{main['registros']}, "
                         f"inválidas {after['invalid']}, vazias {after['null_empty']}, não finitas {after['nonfinite']}.")
    del frame
    roles = {r["entrada"] for r in cli.FLUXOS.get(name, {}).get("ramos", [])}
    inputs = [s for role, s in summary["inspecoes"] if not roles or role in roles]
    before = combined_before(inputs)
    source = spec["label"]
    record = next((r for r in catalog.all() if r.get("routine_flow") == name and r["month"] == month), None)
    stamp = now()
    if not record:
        record = dict(id=uuid4().hex, source=source, uf=spec["uf"], month=month, stage="prepared",
                      routine_flow=name, created=stamp, mapping={}, encoding="UTF-8", versions=[],
                      events=[], library=False, note="Resultado da rotina. Entradas identificadas no relatório.")
    vid = uuid4().hex
    folder = catalog.root / "prepared" / record["id"] / vid
    folder.mkdir(parents=True)
    try:
        dest = folder / "resultado.gpkg"
        shutil.copyfile(gpkg, dest)
        digest = fingerprint(dest)
        artifacts = {"resultado.gpkg": "Resultado em SIRGAS 2000", "resultado_shp.zip": "Shapefile UTF-8",
                     "relatorio.json": "Relatório do fluxo"}
        with ZipFile(folder / "resultado_shp.zip", "w", ZIP_DEFLATED) as z:
            for part in output.glob(file.stem + ".*"):
                if part.suffix.lower() in {".dbf", ".shp", ".prj", ".cpg", ".shx"}:
                    z.write(part, part.name)
        for src, label in [(output / "mapbiomas" / gpkg.name, "Cópia MapBiomas"),
                           (output / "logs" / f"descartados_{name}.gpkg", "Descartados")]:
            if src.exists():
                filename = "mapbiomas.gpkg" if src.parent.name == "mapbiomas" else "descartados.gpkg"
                shutil.copyfile(src, folder / filename)
                artifacts[filename] = label
        review = output / "logs" / f"revisar_{gpkg.stem}.gpkg"
        if review.is_file():
            shutil.copyfile(review, folder / "revisar.gpkg")
            artifacts["revisar.gpkg"] = "Geometrias separadas na reprojeção final · coordenadas Albers"
        day = str(row["data_base"] or "")[:10]
        stages = row.get("etapas", [])
        version = dict(id=vid, created=stamp, workflow=key, workflow_revision=spec["revision"],
                       kind="Rotina · "+source, script=spec["script"], homologated=False, before=before,
                       summary=after, output_crs="EPSG:4674", mapping={}, encoding="UTF-8", repair=True,
                       repaired=sum(s.get("corrigidas", 0) for s in stages), changed_geometry_types=None,
                       exclusions_count=sum(summary["descartes"].values()), artifacts=artifacts, sha256=digest,
                       dates={"base": day} if day else {}, audit=dict(library_version="0.3.6",
                       library_stages=stages, inputs={}, arquivos=summary["entradas"], descartes=summary["descartes"],
                       selected_versions=refs, directory=str(output.relative_to(catalog.root))),
                       area_difference_ha=after["area_ha"]-before["area_ha"] if before["area_complete"] and after["area_complete"] else None)
        (folder/"relatorio.json").write_text(json.dumps(version, ensure_ascii=False, indent=2, default=str), "utf8")
        version["path"] = str(dest.relative_to(catalog.root))
        record.update(created=stamp, filename=gpkg.name, input=version["path"], original=after, sha256=digest,
                      status="Processada — em homologação", collection_date=day or None)
        record["versions"].append(version)
        record["events"].append(dict(time=stamp, action="Rotina registrada · " + gpkg.name))
        catalog.save(record)
        row["load"] = record["id"]
        if review.is_file():
            row["erro"] = f'{summary["descartes"].get("sem parte poligonal após reprojeção final", 0)} registros separados na reprojeção. Consulte revisar.gpkg na versão salva.'
    except Exception:
        shutil.rmtree(folder)
        raise


def sync(catalog, rows, output, month, refs):
    for row in rows:
        try:
            archive(catalog, row, output, month, refs)
        except Exception as exc:
            logging.getLogger("icv").exception("Falha ao registrar %s", row["nome"])
            row.update(status="erro", erro="Saída não registrada no acervo. "+str(exc)[:250])

def copy_inputs(catalog, config, month, selected, bases):
    """Organiza somente as cópias dos membros registrados na versão selecionada."""
    from ..fluxos_v026 import padronizacao as pad

    pending, results = {}, []
    for r, v, spec in candidates(catalog, month):
        if r["id"]+"@"+v["id"] not in selected:
            continue
        name = spec["engine_flow"]
        if r.get("routine_flow"):
            results.append(dict(nome=name, status="já pertence à rotina", erro=""))
            continue
        for original, role in spec["role_map"].items():
            info = v.get("audit", {}).get("inputs", {}).get(role)
            if not info:
                continue
            paths = config.get(name, {}).get(original, [])
            targets = [Path(x) for x in (paths if isinstance(paths, list) else [paths])]
            for member in info.get("members") or [info]:
                rec = catalog.get(member["load_id"])
                path = catalog.resolve(rec["input"])
                possible = [t for t in targets if "*" not in t.name and
                            (len(targets) == 1 or comum._chave(t.stem) == comum._chave(path.stem))]
                if len(possible) != 1 or rec["uf"] != spec["uf"] or rec.get("month") != month:
                    results.append(dict(nome=path.name, status="revisar", erro="Confira ano, UF, competência e destino."))
                    continue
                target = possible[0]
                if not target.is_relative_to(bases) or target.parent.resolve() != target.parent:
                    raise ValueError("Destino fora das pastas da rotina.")
                pending.setdefault(target, []).append((path, member["sha256"]))
    for target, sources in pending.items():
        row = dict(nome=target.name, status="revisar", erro="")
        results.append(row)
        if len(sources) != 1:
            row["erro"] = "Há várias entradas para o mesmo destino."
            continue
        path, expected = sources[0]
        report("Copiando entrada · " + path.name)
        try:
            if fingerprint(path) != expected:
                raise ValueError("A entrada mudou após o processamento.")
            with TemporaryDirectory(dir=bases.parent) as temp:
                dest = Path(temp) / target.name
                if target.suffix.lower() == ".zip" and path.suffix.lower() == ".shp":
                    with ZipFile(dest, "w", ZIP_DEFLATED) as z:
                        for part in pad._partes_shp(path) if path.suffix.lower()==".shp" else [path]:
                            z.write(part, target.stem + part.name[len(path.stem):])
                elif path.suffix.lower() != target.suffix.lower():
                    raise ValueError("Formato diferente do esperado no config.toml.")
                elif path.suffix.lower() == ".shp":
                    for part in pad._partes_shp(path):
                        shutil.copyfile(part, dest.with_name(target.stem + part.name[len(path.stem):]))
                else:
                    shutil.copyfile(path, dest)
                if target.exists() and fingerprint(dest) == fingerprint(target):
                    row["status"] = "já disponível"
                    continue
                pad._aplicar(dest, dest, target, datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
                row["status"] = "copiado"
        except (ValueError, OSError) as exc:
            row["erro"] = str(exc)[:220]
    if not results:
        raise ValueError("A versão não tem entradas identificadas para copiar.")
    return dict(output=str(bases), results=results, changes=[])
