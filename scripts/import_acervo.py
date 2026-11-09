"""Importação local explícita, sem executar scripts legados nem transmitir dados."""
import argparse
import shutil
from pathlib import Path
from uuid import uuid4

from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard.service import extract_archive, register

NAMES = {
    "vw_asv_ipe_sga_publico": "ASVs IPÊ",
    "vw_sga_poligono_publico": "Licenças SGA",
    "vw_embargo_ina_sga_poligono_publico": "Embargos SGA / INÃ",
    "vw_desembargos_ina_sga_poligono_publico": "Desembargos SGA / INÃ",
    "vw_embargo_ina_sga_ponto_publico": "Embargos em pontos",
    "AUTORIZACAO_DESMATE_SEMA": "ASVs SEMA",
    "AREA_EMBARGADA_SIGA_POLIGONO": "Embargos SIGA",
    "AREAS_EMBARGADAS_SEMA": "Embargos SEMA",
    "AREAS_DESEMBARGADAS_SEMA": "Desembargos SEMA",
    "AREAS_DESEMBARGADAS_SIGA_POLIGONO": "Desembargos SIGA",
    "asv_processo_siga": "ASVs SIGA",
    "asv_antes_processo_siga": "ASVs anteriores ao SIGA",
    "Embargos": "Embargos",
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bases", type=Path, required=True, help="Pasta Bases contendo GO, MT e PI")
    parser.add_argument("--pi-revisados", type=Path)
    parser.add_argument("--data-dir", default="data/dashboard")
    args = parser.parse_args()
    cat = Catalog(args.data_dir)
    existing = {(r["uf"], r["filename"], r["stage"]) for r in cat.all()}
    for uf in ["GO", "MT", "PI"]:
        for source in sorted((args.bases / uf).iterdir()):
            if source.suffix.lower() not in {".zip", ".kml"}:
                continue
            directory = cat.root / "inputs" / uuid4().hex
            directory.mkdir(parents=True)
            dest = directory / source.name
            shutil.copyfile(source, dest)
            p = extract_archive(dest, directory / "files") if source.suffix.lower() == ".zip" else dest
            if (uf, p.name, "original") in existing:
                continue
            note = "Acervo real recebido para diagnóstico. Competência não inferida do nome ou da data de recebimento."
            if "ponto" in p.stem:
                note += " Inclusão dos pontos GO no fluxo legado ainda não definida."
            r = register(cat, p, NAMES.get(p.stem, p.stem), uf, note=note)
            print(uf, p.name, r["status"], (r["original"] or {}).get("records"), flush=True)
    if args.pi_revisados:
        for source in sorted(args.pi_revisados.glob("*.shp")):
            if ("PI", source.name, "intermediaria") in existing:
                continue
            directory = cat.root / "inputs" / uuid4().hex
            directory.mkdir(parents=True)
            for sidecar in source.parent.glob(source.stem + ".*"):
                shutil.copyfile(sidecar, directory / sidecar.name)
            p = directory / source.name
            name = NAMES.get(source.stem.removesuffix("_rev"), source.stem)
            r = register(cat, p, name + " · revisada recebida", "PI", stage="intermediaria",
                         note="Intermediária preparada pelo ICV em R e recebida com os scripts. Não é saída final homologada nem resultado produzido por esta aplicação.")
            print("PI", p.name, r["status"], (r["original"] or {}).get("records"), flush=True)


if __name__ == "__main__":
    main()
