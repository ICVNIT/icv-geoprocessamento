import argparse
import json
from pathlib import Path

import geopandas as gpd

from .config import Settings
from .database import engine_from_url, healthcheck, write_table
from .logging_utils import configure_logging
from .pipeline import run
from .validation import validate


def main(argv=None):
    parser = argparse.ArgumentParser(description="ICV: base técnica não homologada")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("validate")
    check.add_argument("input")
    process = sub.add_parser("run")
    process.add_argument("left")
    process.add_argument("right")
    process.add_argument("--output", default="runs")
    process.add_argument("--analysis-crs", required=True)
    process.add_argument("--repair", action="store_true")
    batch = sub.add_parser("batch")
    batch.add_argument("manifest", help="JSON com lista de jobs; caminhos relativos ao JSON")
    sub.add_parser("db-check")
    upload = sub.add_parser("db-load")
    upload.add_argument("input")
    upload.add_argument("table")
    upload.add_argument("--schema", default="public")
    args = parser.parse_args(argv)
    logger = configure_logging("INFO")
    try:
        settings = Settings.from_env()
        logger = configure_logging(settings.log_level)
        logger.info("command_started")
        if args.command == "validate":
            frame = validate(gpd.read_file(args.input))
            print(json.dumps({"count": len(frame), "crs": str(frame.crs)}))
        elif args.command == "run":
            print(
                run(
                    args.left,
                    args.right,
                    args.output,
                    args.analysis_crs,
                    repair_invalid=args.repair,
                )
            )
        elif args.command == "batch":
            manifest = Path(args.manifest).resolve()
            jobs = json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(jobs, list) or not jobs:
                raise ValueError("Lote deve ser lista não vazia")
            for job in jobs:
                if set(job) != {"left", "right", "output", "analysis_crs"}:
                    raise ValueError("Job inválido")
                print(
                    run(
                        manifest.parent / job["left"],
                        manifest.parent / job["right"],
                        manifest.parent / job["output"],
                        job["analysis_crs"],
                    )
                )
        else:
            engine = engine_from_url(settings.database_url)
            try:
                if args.command == "db-check":
                    healthcheck(engine)
                else:
                    write_table(gpd.read_file(args.input), engine, args.table, args.schema)
            finally:
                engine.dispose()
        logger.info("command_completed")
        return 0
    except Exception as exc:
        # Não expor mensagens externas: podem conter credenciais ou dados pessoais.
        logger.error("command_failed_" + type(exc).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
