import argparse
import csv
import io
import json
import os
import secrets
import threading
import webbrowser
from pathlib import Path
from uuid import uuid4

from flask import Flask, abort, jsonify, render_template, request, send_file
from werkzeug.exceptions import HTTPException

from ..database import engine_from_url, healthcheck, write_table
from .catalog import Catalog
from .connection import ConnectionSettings
from .recipes import public_recipes
from .boundary_library import UFS, references, archive
from .defaults import apply, configure, resolve
from .workflows import execute
from .service import (AREA_LABEL, check_month, extract_archive, now, prepare, public_record,
                      read_layer, register, revalidate)


def create_app(data_dir=None):
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=256 * 1024 * 1024,
                      TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"])
    catalog = Catalog(data_dir or os.getenv("ICV_DASHBOARD_DATA", "data/dashboard"))
    app.config["CATALOG"] = catalog
    connection = ConnectionSettings(catalog.root, os.getenv("ICV_DATABASE_URL"))
    token = secrets.token_urlsafe(32)
    mutation_lock = threading.Lock()

    @app.before_request
    def protect():
        if request.method == "POST" and not secrets.compare_digest(request.headers.get("X-ICV-Token", ""), token):
            abort(403)
        if request.method == "POST":
            if (request.view_args or {}).get("identifier", "").startswith("ibge2024-"):
                raise ValueError("Referências da biblioteca são somente leitura.")
            origin = request.headers.get("Origin")
            if origin and origin != request.host_url.rstrip("/"):
                abort(403)

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
        return response

    @app.errorhandler(Exception)
    def error(exc):
        if isinstance(exc, HTTPException):
            return jsonify(error="Pedido recusado. Confira o tamanho do arquivo e atualize a página."), exc.code
        if isinstance(exc, ValueError):
            return jsonify(error=str(exc)), 400
        return jsonify(error="Operação não concluída. Confira o arquivo, a codificação e a conexão. Nenhuma credencial é exibida."), 500

    @app.get("/")
    def home():
        return render_template("index.html", token=token, ufs=UFS)

    @app.get("/favicon.ico")
    def favicon():
        return send_file(Path(app.static_folder) / "favicon.ico", mimetype="image/x-icon")

    @app.get("/api/loads")
    def loads():
        return jsonify(loads=[public_record(catalog, r) for r in catalog.all() if not r.get("library")],
                       library=references(), area_method=AREA_LABEL, database_configured=bool(connection.active_url))

    @app.get("/api/library/<uf>/download")
    def download_reference(uf):
        path, _ = archive(uf)
        return send_file(path, as_attachment=True, download_name=path.name)

    @app.post("/api/upload")
    def upload():
        with mutation_lock:
            f = request.files.get("file")
            if not f or not f.filename:
                raise ValueError("Selecione um arquivo.")
            filename = Path(f.filename.replace("\\", "/")).name
            if Path(filename).suffix.lower() not in {".zip", ".gpkg", ".geojson", ".kml"}:
                raise ValueError("Use ZIP de shapefile, GeoPackage, GeoJSON ou KML.")
            month = check_month(request.form.get("month"))
            directory = catalog.root / "inputs" / uuid4().hex
            directory.mkdir(parents=True)
            saved = directory / filename
            f.save(saved)
            path = extract_archive(saved, directory / "files") if saved.suffix.lower() == ".zip" else saved
            record = register(catalog, path, request.form.get("source", ""), request.form.get("uf"),
                              month, stage="reference" if request.form.get("stage") == "reference" else "original",
                              encoding=request.form.get("encoding", "auto"))
            return jsonify(public_record(catalog, record)), 201

    @app.get("/api/workflows")
    def workflows():
        return jsonify(workflows=public_recipes())

    @app.post("/api/loads/<identifier>/workflow-defaults")
    def workflow_defaults(identifier):
        with mutation_lock:
            record = catalog.get(identifier)
            configure(catalog, record, request.get_json())
            record["events"].append({"time": now(), "action": "Padrão de processamento e limite IBGE 2024 configurados"})
            catalog.save(record)
            return jsonify(ok=True)

    @app.post("/api/loads/<identifier>/workflow-preview")
    def workflow_preview(identifier):
        with mutation_lock:
            return jsonify(execute(catalog, catalog.get(identifier), apply(catalog, catalog.get(identifier), request.get_json()), dry_run=True))

    @app.post("/api/loads/<identifier>/workflow-run")
    def workflow_run(identifier):
        with mutation_lock:
            result = execute(catalog, catalog.get(identifier), apply(catalog, catalog.get(identifier), request.get_json()))
            return jsonify(public_record(catalog, result))

    @app.get("/api/loads/<identifier>/artifacts/<version>/<filename>")
    def workflow_artifact(identifier, version, filename):
        record = catalog.get(identifier)
        found = next((v for v in record["versions"] if v["id"] == version), None)
        if not found or filename not in found.get("artifacts", {}):
            abort(404)
        path = catalog.resolve(found["path"]).parent / filename
        return send_file(path, as_attachment=True, download_name=filename)

    @app.post("/api/loads/<identifier>/validate")
    def validation(identifier):
        with mutation_lock:
            record = catalog.get(identifier)
            body = request.get_json()
            revalidate(catalog, record, body.get("encoding", "auto"), body.get("mapping", {}))
            return jsonify(public_record(catalog, record))

    @app.post("/api/loads/<identifier>/metadata")
    def metadata(identifier):
        with mutation_lock:
            record = catalog.get(identifier)
            record["month"] = check_month(request.get_json().get("month"))
            record["events"].append({"time": now(), "action": "Competência informada pelo operador"})
            catalog.save(record)
            return jsonify(public_record(catalog, record))

    @app.post("/api/loads/<identifier>/baseline")
    def baseline(identifier):
        with mutation_lock:
            record = catalog.get(identifier)
            if not record["original"]:
                raise ValueError("Valide a camada primeiro.")
            catalog.set_baseline(record["uf"] + ":" + record["source"], {
                "schema": record.get("mapped_schema") or record["original"]["schema"],
                "load_id": record["id"], "created": now()})
            record["events"].append({"time": now(), "action": "Operador adotou esquema como referência para esta fonte"})
            catalog.save(record)
            return jsonify(ok=True)

    @app.post("/api/loads/<identifier>/prepare")
    def preparation(identifier):
        with mutation_lock:
            body = request.get_json()
            if resolve(catalog, catalog.get(identifier))["workflow"]:
                raise ValueError("Esta fonte possui fluxo estadual obrigatório. Execute o processamento ICV.")
            if body.get("acknowledge") is not True:
                raise ValueError("Confirme que esta é uma preparação técnica, sem regras legadas.")
            result = prepare(catalog, catalog.get(identifier), repair=body.get("repair") is True,
                             rewrite=body.get("rewrite") is True)
            return jsonify(public_record(catalog, result))

    @app.get("/api/loads/<identifier>/report")
    def report(identifier):
        payload = public_record(catalog, catalog.get(identifier))
        return send_file(io.BytesIO(json.dumps(payload, ensure_ascii=False, indent=2).encode()),
                         mimetype="application/json", as_attachment=True, download_name=f"relatorio_{identifier[:8]}.json")

    @app.get("/api/loads/<identifier>/output/<version>")
    def download(identifier, version):
        record = catalog.get(identifier)
        found = next((v for v in record["versions"] if v["id"] == version), None)
        if not found:
            abort(404)
        return send_file(catalog.resolve(found["path"]), as_attachment=True, download_name="base_preparada.gpkg")

    @app.get("/api/report.csv")
    def summary():
        output = io.StringIO()
        writer = csv.writer(output, delimiter=";")
        writer.writerow(["fonte", "UF", "competencia", "arquivo", "etapa_entrada", "registros",
                         "feicoes_poligonais", "area_ha", "area_completa", "feicoes_preparadas",
                         "area_preparada_ha", "situacao", "metodo_area"])
        for r in catalog.all():
            if r.get("library"):
                continue
            if request.args.get("uf") and request.args["uf"] != r["uf"]:
                continue
            if request.args.get("month") and request.args["month"] != (r["month"] or "unknown"):
                continue
            if request.args.get("source") and request.args["source"] != r["source"]:
                continue
            a = r["original"] or {}
            b = r["versions"][-1]["summary"] if r["versions"] else {}
            if r["versions"] and r["versions"][-1].get("workflow"):
                a = r["versions"][-1]["before"]
            values = [r["source"], r["uf"], r["month"] or "Não informada", r["filename"], r["stage"],
                      a.get("records"), a.get("polygons"), a.get("area_ha"), a.get("area_complete"),
                      b.get("polygons"), b.get("area_ha"), r["status"], AREA_LABEL]
            # Impede execução de fórmulas ao abrir CSV no Excel.
            writer.writerow(["'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v for v in values])
        return send_file(io.BytesIO(output.getvalue().encode("utf-8-sig")), mimetype="text/csv",
                         as_attachment=True, download_name="relatorio_bases.csv")

    def check_connection(url):
        engine = None
        try:
            engine = engine_from_url(url)
            healthcheck(engine)
        except Exception:
            raise ValueError("Não foi possível conectar ao PostGIS. Confira servidor, porta, banco, usuário, senha, SSL e se a extensão PostGIS está instalada.") from None
        finally:
            if engine is not None:
                engine.dispose()

    @app.get("/api/db-settings")
    def db_settings():
        return jsonify(connection.public())

    @app.post("/api/db-check")
    def db_check():
        body = request.get_json(silent=True) or {}
        url = connection.candidate(body)[0] if body else connection.active_url
        check_connection(url)
        return jsonify(ok=True, message="Conexão testada. PostGIS disponível.")

    @app.post("/api/db-settings")
    def save_db_settings():
        with mutation_lock:
            url, profile = connection.candidate(request.get_json())
            check_connection(url)
            connection.apply(url, profile)
            return jsonify(ok=True, message="Conexão salva. Senha criptografada pelo Windows; conexão restaurada ao reabrir.", **connection.public())

    @app.post("/api/db-forget")
    def forget_db_password():
        with mutation_lock:
            connection.forget()
            return jsonify(ok=True, message="Senha salva removida. Dados do servidor preservados.", **connection.public())

    @app.post("/api/loads/<identifier>/publish")
    def publish(identifier):
        with mutation_lock:
            body = request.get_json()
            if body.get("acknowledge") is not True:
                raise ValueError("Confirme a gravação de dados internos no banco configurado.")
            record = catalog.get(identifier)
            if not record["versions"]:
                raise ValueError("Prepare uma versão antes de gravar no banco.")
            frame = read_layer(catalog.resolve(record["versions"][-1]["path"]))
            engine = engine_from_url(connection.active_url)
            try:
                write_table(frame, engine, body.get("table", ""), body.get("schema", "public"))
            finally:
                engine.dispose()
            record["events"].append({"time": now(), "action": "Versão técnica gravada em tabela nova no PostGIS",
                                      "table": body.get("table"), "schema": body.get("schema", "public")})
            catalog.save(record)
            return jsonify(ok=True)

    return app


def main():
    parser = argparse.ArgumentParser(description="Dashboard ICV local")
    parser.add_argument("--data-dir", default=os.getenv("ICV_DASHBOARD_DATA", "data/dashboard"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    from waitress import serve
    app = create_app(args.data_dir)
    url = f"http://127.0.0.1:{args.port}"
    print(f"Dashboard local: {url}", flush=True)
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    serve(app, host="127.0.0.1", port=args.port, threads=4)


if __name__ == "__main__":
    main()
