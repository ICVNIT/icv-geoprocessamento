"""Offline, versioned IBGE references shipped with the application."""
import hashlib
import json
from pathlib import Path
from uuid import uuid4

DIRECTORY = Path(__file__).with_name("boundaries")
UFS = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split()


def entries():
    return json.loads((DIRECTORY / "manifest.json").read_text(encoding="utf-8"))


def identifier(uf):
    return f"ibge2024-{uf}"


def references():
    return [dict(r, id=identifier(r["uf"]), source=f"Limite {r['uf']} IBGE 2024 — biblioteca",
                 filename=r["file"], stage="reference", month=None, library=True)
            for r in entries()]


def archive(uf):
    entry = next((r for r in entries() if r["uf"] == uf), None)
    if not entry:
        raise ValueError("Limite não disponível na biblioteca.")
    path = DIRECTORY / entry["file"]
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
        raise ValueError("Arquivo da biblioteca IBGE ausente ou alterado. Reinstale a biblioteca.")
    return path, entry


def materialize(catalog, uf):
    from .service import extract_archive, register
    # Verify shipped archive even if a copy already exists in the archive.
    path, entry = archive(uf)
    try:
        return catalog.get(identifier(uf))
    except ValueError:
        pass
    directory = catalog.root / "references" / "ibge2024" / uf / uuid4().hex
    layer = extract_archive(path, directory)
    record = register(catalog, layer, f"Limite {uf} IBGE 2024 — biblioteca", uf,
                      stage="reference", identifier=identifier(uf), library=True,
                      note="Referência oficial IBGE 2024 incluída no aplicativo; original preservado.")
    if record.get("error") or not record.get("original"):
        raise ValueError("Não foi possível validar a referência da biblioteca IBGE.")
    record["provenance"] = entry
    catalog.save(record)
    return record
