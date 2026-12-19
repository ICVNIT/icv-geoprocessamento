"""Execução auditável dos fluxos recebidos; saídas candidatas, sem equivalência ArcGIS."""

import csv
import html
import json
import re
import shutil
from datetime import date
from pathlib import Path
from uuid import uuid4

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import CRS
from shapely import make_valid, union_all, get_coordinates, is_valid_reason
from shapely.errors import GEOSException

from .legacy_dates import convert, r_date, text
from .recipes import RECIPES, public_recipes
from .recipe_sources import SCRIPT_HASHES
from .repair_diagnostics import describe_repair
from .progress import report as report_progress
from .service import BIOME_REFERENCE, AREA_CRS, fingerprint, inspect_frame, map_fields, now, read_layer, schema_diff


def lookup(frame, name):
    """ArcGIS trata caixa como indiferente. Sem aproximação de nomes."""
    matches = [c for c in frame.columns if c.casefold() == name.casefold()]
    if len(matches) != 1:
        raise ValueError(f"Campo obrigatório ausente ou ambíguo: {name}. Revise o mapeamento.")
    return matches[0]


def extract_pi(frame, kind, audit):
    frame = frame.copy()
    if any(c.casefold() == "numero_da_" for c in frame.columns) or (kind == "embargo" and any(c.casefold() == "num_auto" for c in frame.columns)):
        if kind != "embargo" and "deten" not in [c.casefold() for c in frame.columns]:
            frame["deten"] = frame[lookup(frame, "Detentor_d")]
            audit["adaptations"].append("Base revisada: Detentor_d → deten, ligação explícita R/ArcPy.")
        return frame
    candidates = [c for key in ("popupinfo", "description") for c in frame.columns if c.casefold() == key]
    if not candidates:
        raise ValueError("PI: faltam campos revisados ou PopupInfo/Description do KML.")
    columns = ("Num_Auto Autuado Local Municipio Area_ha Descricao Data_Reg".split() if kind == "embargo" else
               ("Numero_da_ Data_da_Em Valida_ate Municipio Detentor_d Area_Autor Volume_Sup".split() if kind == "antes" else
                "Numero_da_ Data_da_Em Municipio Valida_ate Detentor_d Area_Autor".split()))
    parsed = []
    for value in frame[candidates[0]]:
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", text(value), re.I | re.S)
        cells = [" ".join(html.unescape(re.sub(r"<[^>]*>", "", c)).split()) for c in cells]
        if len(cells) < len(columns):
            raise ValueError("PI: HTML não contém todas as células previstas no script R. Revise a estrutura; não serão associados campos por semelhança.")
        parsed.append(cells[:len(columns)])
    for i, col in enumerate(columns):
        frame[col] = [row[i] for row in parsed]
    for col in (["Data_Reg"] if kind == "embargo" else ["Data_da_Em", "Valida_ate"]):
        source = frame[col].copy()
        frame[col] = pd.to_datetime(source.map(lambda v: r_date(v, kind == "embargo")))
        audit["date_blanks"][col + " (R)"] = int((source.ne("") & frame[col].isna()).sum())
    if kind != "embargo":
        frame["deten"] = frame["Detentor_d"]
    audit["adaptations"].append("Extração posicional das células HTML conforme R; entidades HTML decodificadas; Detentor_d → deten para ASVs.")
    return frame


def polygon_part(geometry):
    if geometry.geom_type in {"Polygon", "MultiPolygon"}:
        return geometry
    if geometry.geom_type == "GeometryCollection":
        parts = []
        for g in geometry.geoms:
            p = polygon_part(g)
            if p is not None:
                parts.extend(p.geoms if p.geom_type == "MultiPolygon" else [p])
        return union_all(parts) if parts else None
    return None


def clean(frame, role, options, audit, exclusions, *, boundary=False, stage="entrada", allow_points=False):
    if frame.crs is None:
        raise ValueError(f"{role}: CRS ausente. Corrija a fonte; o sistema não presume CRS.")
    out, removed = [], 0
    report_progress(f'Validando geometrias: {role} · {stage}', 0, len(frame))
    for position, (idx, row) in enumerate(frame.iterrows()):
        if position % 256 == 0:
            report_progress(f'Validando geometrias: {role} · {stage}', position, len(frame))
        geom, reason = row.geometry, None
        if geom is None or geom.is_empty:
            reason = ("geometria ausente ou ilegível (camada com anéis incompletos)"
                      if frame.attrs.get("malformed_geometry") else "geometria ausente/vazia")
        elif not np.isfinite(geom.bounds).all():
            reason = "coordenadas não finitas"
        elif frame.crs.is_geographic and (geom.bounds[0] < -180 or geom.bounds[2] > 180 or geom.bounds[1] < -90 or geom.bounds[3] > 90):
            reason = "fora dos limites geográficos do CRS"
        elif not geom.is_valid:
            if boundary or not options.get("repair"):
                raise ValueError(f"{role}: geometria inválida. Autorize reparo das entradas ou revise o limite estadual.")
            try:
                repaired = make_valid(geom)
                audit["repaired"] += 1
                entries = audit.setdefault("repair_features", [])
                entries.append(describe_repair(geom, repaired, frame.crs, role, row['_icv_row'], stage,
                                              include_shapes=len(entries) < 50))
                audit["changed_geometry_types"] += int(repaired.geom_type != geom.geom_type)
                geom = repaired
            except GEOSException:
                reason = "reparo geométrico não concluído pelo GEOS"
        if not reason and geom.geom_type == "GeometryCollection":
            if not options.get("polygon_parts") or boundary:
                raise ValueError(f"{role}: reparo produz GeometryCollection. Autorize extrair somente as partes poligonais ou revise a fonte.")
            component_types = [part.geom_type for part in geom.geoms]
            geom = polygon_part(geom)
            audit.setdefault("polygon_extraction_features", []).append(dict(
                role=role, input_row=int(row["_icv_row"]), component_types=component_types,
                treatment="Partes poligonais na cópia; geometria original preservada no acervo"))
            audit["polygon_extractions"] += 1
        if not reason and (geom is None or geom.is_empty or geom.geom_type not in ({"Point", "MultiPoint"} if allow_points else {"Polygon", "MultiPolygon"})):
            reason = "sem componente poligonal"
        if reason:
            if boundary or not options.get("quarantine"):
                raise ValueError(f"{role}: {reason}. Revise a fonte ou autorize separar registros problemáticos no relatório de exclusões.")
            exclusions.append(dict(role=role, input_row=int(row["_icv_row"]), reason=reason))
            removed += 1
        else:
            if not geom.is_valid:
                raise ValueError(f"{role}: geometria ainda inválida após o reparo.")
            out.append((idx, geom))
    result = frame.loc[[idx for idx, _ in out]].copy()
    if out:
        result.geometry = gpd.GeoSeries([g for _, g in out], index=result.index, crs=frame.crs)
    audit["quarantined"] += removed
    report_progress(f'Geometrias verificadas: {role} · {stage}', len(frame), len(frame))
    return result


def requested(catalog, primary, body, *, recipes=None):
    registry = RECIPES if recipes is None else recipes
    key = body.get("workflow")
    if key not in registry:
        raise ValueError("Selecione um fluxo disponível.")
    spec = registry[key]
    if spec["uf"] != primary["uf"]:
        raise ValueError("O fluxo deve pertencer ao estado da carga principal.")
    if spec.get("biomes") and body.get("confirm_biomes_2019") is not True:
        raise ValueError("Confirme a referência lm_bioma_250 — IBGE 2019.")
    roles = next(r["roles"] for r in public_recipes(registry) if r["id"] == key)
    selection = body.get("inputs", {})
    if not isinstance(selection, dict) or (not spec.get('stage_kind') and primary['id'] not in
            (selection.get('base') if isinstance(selection.get('base'), list) else [selection.get('base')])):
        raise ValueError("A carga aberta deve ser a entrada principal do fluxo.")
    selected = [v for value in selection.values() for v in (value if isinstance(value,list) else [value]) if v]
    if len(set(selected)) != len(selected):
        raise ValueError("Uma mesma carga não pode ocupar dois papéis no fluxo.")
    frames, records, dates = {}, {}, {}
    for role in roles:
        name = role["key"]
        report_progress(f"Lendo e verificando entrada: {role['label']}")
        if not selection.get(name):
            if role.get('optional'):
                continue
            raise ValueError(f"Selecione a entrada: {role['label']}.")
        values = selection[name] if isinstance(selection[name],list) else [selection[name]]
        if len(values)>1 and not role.get('multiple'):
            raise ValueError(f"{role['label']}: selecione somente uma entrada.")
        parts, members = [], []
        for value in values:
            record, frame = requested_member(catalog, value, role, spec)
            members.append(dict(load_id=record['id'], version_id=record.get('selected_version'),
                sha256=record['sha256'], filename=record['filename'], first_row=sum(len(p) for p in parts), rows=len(frame)))
            if parts:
                frame=frame.to_crs(parts[0].crs)
            parts.append(frame)
        frame=gpd.GeoDataFrame(pd.concat(parts,ignore_index=True),crs=parts[0].crs)
        record=dict(record, members=members)
        frame['_icv_row']=np.arange(len(frame))
        records[name], frames[name] = record, frame
        if role["dated"]:
            raw = body.get("dates", {}).get(name, "")
            try:
                dates[name] = date.fromisoformat(raw).isoformat()
            except (ValueError, TypeError):
                raise ValueError(f"Informe a data-base de {role['label']} (AAAA-MM-DD).") from None
    crs = CRS.from_user_input(body.get("analysis_crs") or AREA_CRS)
    if not crs.is_projected or any(abs(a.unit_conversion_factor - 1) > 1e-9 for a in crs.axis_info[:2]):
        raise ValueError("A projeção de processamento precisa usar metros. Não calcular hectares em graus.")
    return key, spec, records, frames, dates, crs


def requested_member(catalog, value, role, spec):
        name=role['key']
        load_id, _, version_id = value.partition('@')
        record = dict(catalog.get(load_id))
        if version_id:
            if not spec.get('stage_kind'):
                raise ValueError('Resultados preparados só podem entrar nas etapas nacionais.')
            version=next((v for v in record['versions'] if v['id']==version_id),None)
            if not version:
                raise ValueError('Versão de entrada não encontrada.')
            record.update(input=version['path'], sha256=version['sha256'], mapping={}, encoding='UTF-8',
                          selected_version=version_id, filename=Path(version['path']).name)
        if record["uf"] != spec["uf"] and not (spec.get("prepared") and name not in {"limite", "biomas"}):
            raise ValueError(f"{role['label']}: estado incompatível.")
        if name in {"limite", "biomas"} and record["stage"] != "reference":
            raise ValueError("Importe o limite com finalidade Referência — limite estadual.")
        if name not in {"limite", "biomas"} and record["stage"] == "reference":
            raise ValueError("Uma referência de limite não pode ocupar o papel de base a processar.")
        path = catalog.resolve(record["input"])
        if fingerprint(path) != record["sha256"]:
            raise ValueError(f"{role['label']}: arquivo alterado; importe novamente.")
        frame = map_fields(read_layer(path, record["encoding"], uf=record['uf']), record["mapping"])
        baseline = catalog.baseline(record["uf"] + ":" + record["source"])
        diff = schema_diff(inspect_frame(frame)["schema"], baseline["schema"] if baseline else None)
        if not version_id and (diff["removed"] or diff["changed"]):
            raise ValueError(f"{role['label']}: esquema incompatível com a referência aprovada; revise campos/tipos.")
        if name == "limite" and spec["uf"] != "BRA":
            for col in frame.columns:
                if col.casefold() == "sigla_uf" and set(frame[col].map(text)) != {spec["uf"]}:
                    raise ValueError("O atributo SIGLA_UF do limite não corresponde ao estado do fluxo.")
        if any(c.startswith("_icv_") for c in frame.columns):
            raise ValueError("A entrada usa nomes reservados _icv_.")
        frame["_icv_row"] = np.arange(len(frame))
        if not len(frame):
            raise ValueError(f"{role['label']}: entrada vazia.")
        return record,frame


def normalize(frame, branch, key, base_date, audit):
    report_progress(f"Padronizando campos, datas e áreas: {branch['label']}")
    columns = {name: lookup(frame, name) for name in branch["fields"]}
    def values(name):
        return frame[columns.get(name) or lookup(frame, name)].map(text)
    output = gpd.GeoDataFrame(geometry=frame.geometry.copy(), crs=frame.crs)
    output["detentor"] = values(branch["holder"]) if branch["holder"] else " "
    output["cpf_cnpj_d"] = values(branch["tax"]) if branch["tax"] else " "
    output["source"], output["uf"] = branch["source"], values("uf") if key.startswith("bra_") else key[:2].upper()
    process = values(branch["process"])
    if key == "go_ipe":
        process = process.str.replace(r"[^0-9]", "", regex=True)
    output["src_cd_pro"] = process
    # IDs locais reproduzíveis, sem fingir OBJECTIDs temporários do ArcGIS.
    ids = frame["_icv_row"].map(lambda n: str(int(n)))
    separator = "-" if "-asv-" in branch["prefix"] or key == "es_embargo" else ""
    output["source_cod"] = (output["uf"].str.lower() if key.startswith("bra_") else "") + branch["prefix"] + ids + ("" if key.startswith("bra_") else separator) + process
    desc = branch["description"]
    output["descriptio"] = " " if not desc else values(desc[0])
    if len(desc) == 2:
        output["descriptio"] = output["descriptio"] + ("-" if key == "es_embargo" else " - ") + values(desc[1])
    if key == "go_ipe":
        output["descriptio"] = output["descriptio"].str.slice(0, 250)
    embargo = "embargo" in key
    for dest in (["embargo_dt", "charged_at"] if embargo else ["author_dat", "expira_dat"]):
        output[dest] = pd.Series(None, index=output.index, dtype="string")
    for dest, (source, mode) in branch["dates"].items():
        raw = frame[columns[source]]
        is_action = dest != "expira_dat"
        parsed = raw.map(lambda value: convert(value, mode, collection_date=base_date if is_action else None))
        values_out = []
        for idx, value in parsed.items():
            value = text(value).strip() or None
            if is_action and value:
                try:
                    action_date = date.fromisoformat(value)
                except ValueError:
                    value = None
                else:
                    if action_date > date.fromisoformat(base_date):
                        audit["future_dates"].append(dict(
                            role=branch["key"], input_row=int(frame.loc[idx, "_icv_row"]),
                            field=dest, action_date=value, collection_date=base_date,
                            treatment="NULL; registro e geometria preservados"))
                        value = None
            values_out.append(value)
        output[dest] = pd.Series(values_out, index=output.index, dtype="string")
        audit["date_blanks"][branch["key"] + ":" + dest] = int((raw.map(text).str.strip().ne("") & output[dest].isna()).sum())
    output["dat_d_base"], output["transparen"], output["jurisdicti"] = base_date, "Ativa", "Federal" if key.startswith("bra_") else "Estadual"
    output["embarg_are" if embargo else "asv_area"] = output.to_crs(AREA_CRS).area / 10000
    lengths = {"detentor": 250, "cpf_cnpj_d": 100, "source": 50, "uf": 80, "source_cod": 150,
               "src_cd_pro": 100, "descriptio": 250, "dat_d_base": 50, "transparen": 50, "jurisdicti": 80}
    for field, maximum in lengths.items():
        count = int(output[field].map(text).str.len().gt(maximum).sum())
        if count:
            audit["adaptations"].append(f"{branch['key']}:{field}: {count} valores excedem {maximum} caracteres previstos no legado; preservados sem truncamento silencioso.")
    output["_icv_row"], output["_icv_role"] = frame["_icv_row"], branch["key"]
    return output


def combined_before(summaries):
    """Soma diagnósticos nas entradas, sem reprojetar geometrias inválidas para contar novamente."""
    if len(summaries) == 1:
        return summaries[0].copy()
    result = summaries[0].copy()
    for field in ["records", "polygons", "null_empty", "invalid", "nonfinite", "outside_crs_bounds", "area_features", "suspect_text_cells"]:
        result[field] = sum(s[field] for s in summaries)
    values = [s["area_ha"] for s in summaries if s["area_ha"] is not None]
    result["area_ha"] = sum(values) if values else None
    result["area_complete"] = all(s["area_complete"] for s in summaries)
    result["schema"] = {}
    result["geometry_types"] = {}
    for s in summaries:
        for key, value in s["geometry_types"].items():
            result["geometry_types"][key] = result["geometry_types"].get(key, 0) + value
    result["crs"] = "; ".join(sorted({str(s["crs"]) for s in summaries}))
    result["warnings"] = sorted({w for s in summaries for w in s["warnings"]})
    return result


def finalize_geometry(frame, options, audit, exclusions, *, recalculate_area=True):
    """Valida também a reprojeção final, mantendo linhagem e consentimentos."""
    projected = frame.to_crs(epsg=4674)
    parts = []
    for role, group in projected.groupby("_icv_role", sort=False):
        repairs_before = len(audit.get("repair_features", []))
        exclusions_before = len(exclusions)
        try:
            cleaned = clean(group, role, options, audit, exclusions, stage='reprojeção final EPSG:4674')
        except ValueError as exc:
            raise ValueError(f"Saída SIRGAS 2000 — {exc}") from exc
        for entry in audit.get("repair_features", [])[repairs_before:]:
            entry["stage"] = "reprojeção final EPSG:4674"
        for entry in exclusions[exclusions_before:]:
            entry["reason"] = "saída EPSG:4674: " + entry["reason"]
        audit["stages"].append(dict(role=role, operation="validação/reparo final EPSG:4674",
                                    records=len(cleaned), removed=len(group)-len(cleaned)))
        parts.append(cleaned)
    result = gpd.GeoDataFrame(pd.concat(parts).sort_index(), crs=projected.crs) if parts else projected
    for field in ("asv_area", "embarg_are", "aif_area"):
        if field in result and recalculate_area:
            result[field] = result.to_crs(AREA_CRS).area / 10000
    return result.reset_index(drop=True)


def project_reference(frame, crs, role, options, audit):
    """Repara somente a cópia reprojetada; entrada é validada estritamente antes."""
    report_progress('Reprojetando e validando a referência territorial')
    projected = frame.to_crs(crs)
    for idx, geom in projected.geometry.items():
        if geom is None or geom.is_empty or not np.isfinite(get_coordinates(geom)).all():
            raise ValueError(f"{role}: reprojeção do limite produziu coordenadas inválidas. Confira o CRS das operações.")
        if geom.is_valid:
            continue
        reason = is_valid_reason(geom)
        if not options.get('repair'):
            raise ValueError(f"{role}: limite válido na origem ficou inválido após reprojeção. Ative o reparo das cópias nas opções de processamento. Motivo: {reason}.")
        repaired = make_valid(geom)
        # Referências nunca são descartadas nem têm componentes retirados silenciosamente.
        if (repaired.is_empty or not repaired.is_valid
                or repaired.geom_type not in {'Polygon', 'MultiPolygon'}
                or not np.isfinite(get_coordinates(repaired)).all()):
            raise ValueError(f"{role}: reparo da referência reprojetada não produziu uma geometria poligonal válida. Revise a referência ou o CRS.")
        audit.setdefault('reference_repairs', []).append(dict(
            role=role, input_row=int(frame.loc[idx, '_icv_row']),
            stage='referência após reprojeção', reason=reason,
            geometry_before=geom.geom_type, geometry_after=repaired.geom_type,
            area_delta_m2=float(repaired.area - geom.area),
            original_preserved=True))
        projected.at[idx, projected.geometry.name] = repaired
    if audit.get('reference_repairs'):
        audit['adaptations'].append('Referência territorial reparada somente na cópia reprojetada, com autorização de reparo. Consulte reference_repairs; original IBGE preservado. Não integra a contagem de reparos da base.')
    return projected


def execute(catalog, primary, body, *, dry_run=False):
    key, spec, records, frames, dates, crs = requested(catalog, primary, body)
    options = {k: body.get(k) is True for k in ("repair", "quarantine", "polygon_parts", "accept_text_warning")}
    audit = dict(repaired=0, changed_geometry_types=0, polygon_extractions=0,
                 quarantined=0, date_blanks={}, future_dates=[], adaptations=[], stages=[], inputs={})
    exclusions, outputs, rejected = [], [], []
    for role, frame in frames.items():
        audit["inputs"][role] = dict(load_id=records[role]["id"], sha256=records[role]["sha256"],
                                     filename=records[role]["filename"], encoding=records[role]["encoding"],
                                     provenance=records[role].get("provenance"),
                                     mapping=records[role]["mapping"], summary=inspect_frame(frame.drop(columns="_icv_row")))
    reference_role = "biomas" if spec.get("biomes") else "limite"
    boundary = clean(frames[reference_role], reference_role, options, audit, exclusions, boundary=True)
    if spec.get("biomes"):
        boundary = boundary.loc[boundary[lookup(boundary, "Bioma")] == "Caatinga"].copy()
        if boundary.empty:
            raise ValueError("A referência de biomas não contém Bioma = Caatinga.")
    boundary = project_reference(boundary, crs, reference_role, options, audit)
    if not np.isfinite(boundary.total_bounds).all() or not boundary.is_valid.all():
        raise ValueError("Limite inválido após reprojeção.")
    boundary_union = boundary.geometry.union_all()
    for b in spec["branches"]:
        role = b["key"]
        frame = frames[role]
        if b["kml"]:
            frame = extract_pi(frame, b["kml"], audit)
        for field in b["fields"]:
            lookup(frame, field)
        if inspect_frame(frame)["suspect_text_cells"]:
            if not options["accept_text_warning"]:
                raise ValueError(f"{b['label']}: possível acentuação incorreta. Revise a codificação ou confirme explicitamente a preservação dos textos com alerta.")
            audit["adaptations"].append(f"{role}: operador aceitou preservar textos com suspeita de acentuação; não houve correção automática.")
        frame = clean(frame, role, options, audit, exclusions).to_crs(crs)
        frame = clean(frame, role, options, audit, exclusions, stage='após reprojeção para operações')
        if len(frame) and (not np.isfinite(frame.total_bounds).all() or not frame.is_valid.all()):
            raise ValueError(f"{role}: reprojeção não produziu geometria válida/finita.")
        if b["erase"]:
            erase = clean(frames[b["erase"]], b["erase"], options, audit, exclusions).to_crs(crs)
            erase = clean(erase, b["erase"], options, audit, exclusions)
            if len(erase):
                if not np.isfinite(erase.total_bounds).all() or not erase.is_valid.all():
                    raise ValueError("Desembargo inválido após reprojeção.")
                # Consulta somente desembargos próximos, sem construir um overlay nacional por feição.
                tree = erase.sindex
                differences = []
                report_progress('Removendo áreas desembargadas', 0, len(frame))
                for position, geom in enumerate(frame.geometry):
                    if position % 256 == 0:
                        report_progress('Removendo áreas desembargadas', position, len(frame))
                    positions = tree.query(geom, predicate="intersects")
                    differences.append(geom.difference(erase.geometry.iloc[positions].union_all()) if len(positions) else geom)
                frame.geometry = gpd.GeoSeries(differences, index=frame.index, crs=crs)
            eliminated = frame.geometry.is_empty
            exclusions.extend(dict(role=role, input_row=int(row), reason="totalmente coberto por desembargo") for row in frame.loc[eliminated, "_icv_row"])
            frame = frame.loc[~eliminated].copy()
            frame = clean(frame, role, options, audit, exclusions, stage='após remoção de desembargos')
            audit["stages"].append(dict(role=role, operation="difference", records=len(frame), removed=int(eliminated.sum())))
        report_progress('Selecionando registros que intersectam o limite territorial')
        inside = pd.Series(True, index=frame.index) if spec.get("biomes") else frame.intersects(boundary_union)
        exclusions.extend(dict(role=role, input_row=int(row), reason="não intersecta limite estadual") for row in frame.loc[~inside, "_icv_row"])
        frame = frame.loc[inside].copy()
        audit["stages"].append(dict(role=role, operation="intersects (sem recorte)", records=len(frame), removed=int((~inside).sum())))
        if spec.get("biomes"):
            result = frame.copy()
            result["_icv_role"] = role
            result["src_cd_pro"] = result[lookup(result, "src_cd_pro")]
            result["descriptio"] = result[lookup(result, "descriptio")]
        else:
            result = normalize(frame, b, key, dates[role], audit)
        keep = pd.Series(True, index=result.index)
        if b["filter_rule"] == "go_sga":
            keep = result.descriptio.isin(["Desmatamento", "Renovação de licença para desmatamento"])
        if b["filter_rule"] == "mt_asv":
            keep = ~result.descriptio.str.lower().str.contains("geral|isolad", regex=True, na=False)
        if spec.get("biomes"):
            rules = json.loads(Path(__file__).with_name("federal_rules.json").read_text(encoding="utf-8"))
            rule = rules["filtered" if key.endswith("filtered") else "unused"]
            selected = result.src_cd_pro.map(text).isin(rule["processes"]) | result.descriptio.isin(rule["descriptions"])
            pmfs = result.descriptio.eq("PMFS/POA")
            caatinga = result.intersects(boundary_union)
            keep = (~selected | (pmfs & caatinga)) if key.endswith("filtered") else (selected | (pmfs & ~caatinga))
            if not key.endswith("filtered"):
                # The legacy Merge repeats matches present in both selections.
                overlap = selected & pmfs & ~caatinga
                if overlap.any():
                    raise ValueError("As seleções legadas de não aproveitadas se sobrepõem. Revise a lista de processos antes de consolidar; não duplicar silenciosamente.")
        rejected.append(result.loc[~keep].copy())
        exclusions.extend(dict(role=role, input_row=int(row), reason="não utilizada pelo filtro de descrição") for row in result.loc[~keep, "_icv_row"])
        outputs.append(result.loc[keep].copy())
        audit["stages"].append(dict(role=role, operation="normalização/filtro", records=int(keep.sum()), removed=int((~keep).sum())))
    output = gpd.GeoDataFrame(pd.concat(outputs, ignore_index=True), crs=crs)
    discarded = gpd.GeoDataFrame(pd.concat(rejected, ignore_index=True), crs=crs)
    if output.source_cod.duplicated().any():
        raise ValueError("source_cod duplicado entre entradas. Revise identificadores antes da consolidação; nenhum código será inventado para desfazer a colisão.")
    audit["adaptations"] += [
        "Geometria: reparo GEOS quando autorizado, antes das operações espaciais; resultados podem diferir de ArcGIS/S2.",
        "source_cod usa posição original zero-based da feição, preservada em linhagem.csv; não reproduz OBJECTID/FID temporário do ArcGIS.",
        "Operações usam o CRS métrico informado. Áreas são calculadas após reprojeção explícita para Albers/SIRGAS 2000, com parâmetros em homologação.",
        "Registros problemáticos somente são separados com autorização; originais sempre preservados."]
    if spec["notes"]:
        audit["adaptations"].append(spec["notes"])
    return finish(catalog, primary, body, dry_run, key, spec, records, frames, dates,
                  crs, options, audit, exclusions, output, discarded, boundary)


def finish(catalog, primary, body, dry_run, key, spec, records, frames, dates,
           crs, options, audit, exclusions, output, discarded, boundary):
    output = finalize_geometry(output, options, audit, exclusions, recalculate_area=not spec.get('preserve_area'))
    discarded = finalize_geometry(discarded, options, audit, exclusions, recalculate_area=not spec.get('preserve_area'))
    def public_frame(f):
        return f.drop(columns=["_icv_row", "_icv_role"])
    result_frame = public_frame(output)
    summary = inspect_frame(result_frame)
    if len(output) and (summary["invalid"] or summary["null_empty"] or summary["nonfinite"]):
        raise ValueError("A saída não passou na validação geométrica.")
    before = combined_before([audit["inputs"][b["key"]]["summary"] for b in spec["branches"] if b["key"] in audit["inputs"]])
    details = dict(workflow=key, workflow_revision=spec["revision"], script=spec["script"],
                   reference_scripts_sha256=SCRIPT_HASHES,
                   homologated=False, analysis_crs=crs.to_string(), area_crs=AREA_CRS, output_crs="EPSG:4674",
                   biome_reference=dict(BIOME_REFERENCE, applied=bool(spec.get("biomes"))), date_policy="acoes_ate_data_obtencao_null_v1",
                   future_dates_count=len(audit["future_dates"]), dates=dates, options=options,
                   audit=audit, before=before, summary=summary, exclusions_count=len(exclusions),
                   unused_count=len(discarded), repaired=audit["repaired"],
                   stored_area_policy='preservada conforme biblioteca recebida' if spec.get('preserve_area') else 'recalculada em Albers/SIRGAS 2000',
                   changed_geometry_types=audit["changed_geometry_types"])
    if dry_run:
        if body.get("visual_preview") is True:
            report_progress('Preparando a amostra vinculada e o mapa da prévia')
            from .preview import build_preview
            details["map"] = build_preview(frames, output, boundary, spec, exclusions,
                                           audit.get("repair_features", []), crs)
        return details
    if body.get("acknowledge") is not True:
        raise ValueError("Confirme as adaptações e o uso para testes antes de gravar o resultado.")
    version = uuid4().hex
    directory = catalog.root / "prepared" / primary["id"] / version
    directory.mkdir(parents=True, exist_ok=False)
    try:
        path = directory / "resultado.gpkg"
        report_progress('Gravando resultado no acervo')
        result_frame.to_file(path, layer="resultado", driver="GPKG", index=False)
        report_progress('Conferindo o arquivo gravado')
        saved = read_layer(path)
        if len(saved) != len(result_frame) or saved.crs != result_frame.crs:
            raise ValueError("Saída gravada diverge da saída calculada.")
        saved_summary = inspect_frame(saved)
        if any(saved_summary[k] for k in ("invalid", "null_empty", "nonfinite")):
            raise ValueError("A geometria gravada não passou na validação; resultado não publicado.")
        artifacts = {"resultado.gpkg": "Saída do fluxo", "linhagem.csv": "Relação com registros de origem",
                     "exclusoes.csv": "Registros separados e motivos", "datas_inconsistentes.csv": "Datas futuras substituídas por NULL", "relatorio.json": "Relatório desta execução"}
        artifacts['reparos.csv'] = 'Motivos e comparação dos reparos'
        if spec.get('theme') in {'ASVs','Embargos'}:
            from pathlib import Path as FilePath
            from tempfile import TemporaryDirectory
            from zipfile import ZipFile, ZIP_DEFLATED
            report_progress('Gerando cópia em shapefile')
            try:
                with TemporaryDirectory(dir=directory) as temp:
                    target = path.with_name('resultado_shp.zip')
                    shp = FilePath(temp) / 'resultado.shp'
                    result_frame.rename(columns={'source_action': 'source_act'}).to_file(
                        shp, driver='ESRI Shapefile', encoding='UTF-8', index=False)
                    with ZipFile(target, 'w', ZIP_DEFLATED) as archive:
                        for part in shp.parent.glob('resultado.*'):
                            archive.write(part, part.name)
                    artifacts[target.name] = 'Shapefile UTF-8 (ZIP) · textos limitados a 254 bytes'
            except (ValueError, OSError, RuntimeError) as exc:
                audit['adaptations'].append(f'Cópia SHP indisponível. Use o GeoPackage. {exc}')
            personal = [c for c in ('detentor','cpf_cnpj_d') if c in result_frame]
            if personal:
                result_frame.drop(columns=personal).to_file(directory / 'mapbiomas.gpkg',
                    layer='resultado', driver='GPKG', index=False)
                artifacts['mapbiomas.gpkg'] = 'Cópia MapBiomas sem os campos de detentor e CPF/CNPJ'
        if len(discarded):
            public_frame(discarded).to_file(directory / "nao_utilizadas.gpkg", layer="nao_utilizadas", driver="GPKG", index=False)
            artifacts["nao_utilizadas.gpkg"] = "Não utilizadas pelo filtro"
        report_progress('Gerando relatórios e registrando a versão')
        for filename, data, fields in [
            ('reparos.csv', [dict(entrada=e['role'], linha_original=e['input_row'], etapa=e['stage'],
                motivo=e['reason'], tipo_antes=e['before']['type'], tipo_depois=e['after']['type'],
                partes_antes=e['before']['parts'], partes_depois=e['after']['parts'],
                aneis_antes=e['before']['rings'], aneis_depois=e['after']['rings'],
                valida_antes=e['before']['valid'], valida_depois=e['after']['valid'],
                area_antes_ha=e['before']['area_ha'], area_depois_ha=e['after']['area_ha'],
                diferenca_ha=e['area_delta_ha'], longitude=(e['location'] or [None,None])[0],
                latitude=(e['location'] or [None,None])[1]) for e in audit.get('repair_features', [])],
             ['entrada','linha_original','etapa','motivo','tipo_antes','tipo_depois','partes_antes','partes_depois',
              'aneis_antes','aneis_depois','valida_antes','valida_depois','area_antes_ha','area_depois_ha',
              'diferenca_ha','longitude','latitude']),
            ("datas_inconsistentes.csv", audit["future_dates"], ["role", "input_row", "field", "action_date", "collection_date", "treatment"]),
            ("exclusoes.csv", exclusions, ["role", "input_row", "reason"]),
            ("linhagem.csv", [lineage_entry(records, row, i) for i, row in output.iterrows()],
             ["role", "load_id", "version_id", "input_row", "group_row", "output_row"]),
        ]:
            with (directory / filename).open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fields, delimiter=";")
                writer.writeheader()
                writer.writerows(data)
        details.update(id=version, created=now(), kind=f"Fluxo ICV · {spec['label']} · em homologação",
                       path=str(path.relative_to(catalog.root)), artifacts=artifacts, sha256=fingerprint(path),
                       mapping=primary["mapping"], encoding=primary["encoding"], repair=options["repair"],
                       area_difference_ha=summary["area_ha"] - before["area_ha"] if summary["area_complete"] and before["area_complete"] else None)
        report = {k: v for k, v in details.items() if k != "path"}
        (directory / "relatorio.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        primary["versions"].append(details)
        primary["status"] = "Processada — em homologação"
        primary["events"].append(dict(time=now(), action=f"Fluxo {key} executado; versão {version}; não homologada"))
        catalog.save(primary)
    except Exception:
        shutil.rmtree(directory)
        raise
    return primary


def lineage_entry(records, row, output_row):
    role, position=str(row['_icv_role']), int(row['_icv_row'])
    record=records[role]
    member=next((m for m in record.get('members',[]) if m['first_row']<=position<m['first_row']+m['rows']),{})
    return dict(role=role,load_id=member.get('load_id',record['id']), version_id=member.get('version_id'),
        input_row=position-member.get('first_row',0),group_row=position,output_row=output_row)
