"""Inicializador Windows: Python embarcado, acervo separado e servidor local."""
import json
import os
from pathlib import Path
import sys
import threading
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from waitress import create_server
from .app import create_app
from .updates import Updates, desktop_home
from .. import __version__


class LocalServer:
    def __init__(self, directory, updates=None):
        self.condition = threading.Condition()
        self.active = 0
        self.closing = False
        self.app = create_app(directory)
        if updates:
            @self.app.route("/api/desktop-updates", methods=["GET", "POST"])
            def desktop_updates():
                from flask import request
                if request.method == "POST":
                    updates.check()
                return updates.status()
        self.server = create_server(self.dispatch, host="127.0.0.1", port=0, threads=4)
        self.url = f"http://127.0.0.1:{self.server.effective_port}"

    def dispatch(self, environ, start_response):
        with self.condition:
            if self.closing:
                start_response("503 Service Unavailable", [("Content-Type", "text/plain")])
                return [b"Aplicacao encerrando."]
            self.active += 1
        def response():
            result = None
            try:
                result = self.app(environ, start_response)
                yield from result
            finally:
                if result is not None and hasattr(result, "close"):
                    result.close()
                with self.condition:
                    self.active -= 1
                    self.condition.notify_all()
        return response()

    def start(self):
        threading.Thread(target=self.server.run, daemon=True).start()

    def stop(self):
        with self.condition:
            self.closing = True
            while self.active:
                self.condition.wait(timeout=0.5)
        self.server.close()
        self.server.task_dispatcher.shutdown()


class Desktop:
    def __init__(self, root, home):
        self.root, self.home = root, home
        self.server = None
        self.lock_file = None
        self.stopping = None
        self.next_directory = None
        self.autostart = None
        self.preference = home / "acervo.json"
        self.directory = home / "data" / "dashboard"
        try:
            saved = json.loads(self.preference.read_text(encoding="utf-8"))
            self.directory = Path(saved["directory"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        root.title("ICV — Gestão de bases")
        root.iconbitmap(default=str(Path(__file__).parent / "static" / "favicon.ico"))
        root.geometry("680x500")
        root.minsize(620, 480)
        root.configure(bg="#f4f7f4")
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background="#f4f7f4")
        style.configure("TLabel", background="#f4f7f4", font=("Segoe UI", 10))
        style.configure("TButton", font=("Segoe UI", 10), padding=9)
        body = ttk.Frame(root, padding=24)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="ICV | Gestão de bases", font=("Segoe UI", 19, "bold")).pack(anchor="w")
        ttk.Label(body, text=f"Aplicação local • v{__version__}", foreground="#176044").pack(anchor="w", pady=(3, 18))
        self.status = tk.StringVar(value="Para começar, clique em Iniciar aplicação. Se já tem um acervo, selecione a pasta antes de iniciar.")
        ttk.Label(body, textvariable=self.status, wraplength=580).pack(anchor="w", pady=(0, 12))
        ttk.Label(body, text="Pasta do acervo (contém catalog.sqlite):").pack(anchor="w")
        self.path_label = tk.StringVar(value=str(self.directory))
        ttk.Label(body, textvariable=self.path_label, wraplength=580).pack(anchor="w", pady=6)
        self.choose_button = ttk.Button(body, text="Selecionar acervo existente…", command=self.choose)
        self.choose_button.pack(anchor="w", pady=(0, 12))
        row = ttk.Frame(body)
        row.pack(anchor="w")
        self.start_button = ttk.Button(row, text="Iniciar aplicação", command=self.start)
        self.start_button.pack(side="left", padx=(0, 10))
        self.open_button = ttk.Button(row, text="Abrir painel", command=self.open, state="disabled")
        self.open_button.pack(side="left")
        self.stop_button = ttk.Button(row, text="Encerrar", command=self.close)
        self.stop_button.pack(side="left", padx=10)
        ttk.Label(body, text="Fechar apenas a aba não encerra a aplicação. Use Encerrar nesta janela.", wraplength=580).pack(anchor="w", pady=(18, 0))
        self.updates = Updates(home) if getattr(sys, "frozen", False) else None
        if self.updates:
            line = ttk.Frame(body)
            line.pack(fill="x", pady=(16, 0))
            check = ttk.Button(line, text="Verificar atualizações", command=self.updates.check)
            check.pack(side="left")
            message = ttk.Label(line, wraplength=390)
            message.pack(side="left", padx=12)
            def update_label():
                message.configure(text=self.updates.message)
                check.configure(state="disabled" if self.updates.lock.locked() else "normal")
                root.after(600, update_label)
            self.updates.check()
            update_label()
        root.protocol("WM_DELETE_WINDOW", self.close)
        if (self.directory / "catalog.sqlite").exists():
            self.autostart = root.after(250, self.start)

    def choose(self):
        if self.stopping:
            return
        if self.autostart is not None:
            self.root.after_cancel(self.autostart)
            self.autostart = None
        selected = filedialog.askdirectory(title="Selecione data/dashboard da instalação anterior", parent=self.root)
        if selected:
            directory = Path(selected)
            if not (directory / "catalog.sqlite").is_file():
                messagebox.showerror("Acervo não encontrado", "Selecione a pasta data/dashboard que contém catalog.sqlite.", parent=self.root)
                return
            if self.server:
                if directory.resolve() == self.directory.resolve():
                    return
                self.next_directory = directory
                self.begin_stop()
            else:
                self.directory = directory
                self.path_label.set(str(directory))
                self.status.set("Acervo selecionado. Clique em Iniciar aplicação.")

    def start(self):
        self.autostart = None
        if self.server or self.stopping:
            return
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            # Impede dois executáveis usando o mesmo catálogo simultaneamente.
            import msvcrt
            self.lock_file = (self.directory / "desktop.lock").open("a+b")
            self.lock_file.seek(0)
            if not self.lock_file.read(1):
                self.lock_file.write(b"0")
                self.lock_file.flush()
            self.lock_file.seek(0)
            msvcrt.locking(self.lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            self.server = LocalServer(self.directory, self.updates)
            self.preference.write_text(json.dumps({"directory": str(self.directory)}, ensure_ascii=False), encoding="utf-8")
            self.server.start()
        except Exception:
            if self.server:
                self.server.stop()
                self.server = None
            if self.lock_file:
                self.lock_file.close()
                self.lock_file = None
            messagebox.showerror("Não foi possível iniciar", "Confira se a pasta permite gravação e se outra instância já está usando o acervo. Extraia o pacote completo antes de abrir.", parent=self.root)
            return
        self.start_button.configure(state="disabled")
        self.choose_button.configure(state="normal", text="Trocar acervo…")
        self.open_button.configure(state="normal")
        self.status.set("Aplicação em execução neste computador. " + self.server.url)
        self.open()

    def open(self):
        if self.server:
            webbrowser.open(self.server.url)

    def close(self):
        if self.stopping:
            return
        self.next_directory = None
        if self.server:
            self.begin_stop()
        else:
            self.root.destroy()

    def begin_stop(self):
        self.stop_button.configure(state="disabled")
        self.choose_button.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        action = "Trocando acervo" if self.next_directory else "Encerrando"
        self.status.set(action + "… aguardando operações em andamento terminarem.")
        server, self.server = self.server, None
        self.stopping = threading.Thread(target=server.stop, daemon=True)
        self.stopping.start()
        self.root.after(100, self.wait_stop)

    def wait_stop(self):
        if self.stopping.is_alive():
            self.root.after(100, self.wait_stop)
            return
        self.stopping = None
        if self.lock_file:
            self.lock_file.close()
            self.lock_file = None
        if self.next_directory is None:
            self.root.destroy()
            return
        self.directory, self.next_directory = self.next_directory, None
        self.path_label.set(str(self.directory))
        self.stop_button.configure(state="normal")
        self.choose_button.configure(state="normal", text="Selecionar acervo existente…")
        self.start_button.configure(state="normal")
        self.status.set("Acervo alterado. Iniciando…")
        self.start()


def smoke_test(destination):
    """Verificação do binário distribuído, sem acessar credenciais/bases reais."""
    import tempfile
    import geopandas as gpd
    from shapely.geometry import box
    from ..database import engine_from_url
    from .service import inspect_frame, read_layer
    result = {"ok": False}
    try:
        window = tk.Tk()
        window.withdraw()
        window.destroy()
        with tempfile.TemporaryDirectory() as tmp:
            frame = gpd.GeoDataFrame({"id": [1]}, geometry=[box(-55, -15, -54.99, -14.99)], crs=4674)
            path = Path(tmp) / "teste.gpkg"
            frame.to_file(path, driver="GPKG")
            text_path = Path(tmp) / "acentos.shp"
            frame.assign(descricao="Autorização São João").to_file(text_path, encoding="ISO-8859-1", index=False)
            normalized_text = read_layer(text_path)
            assert normalized_text.descricao.iloc[0] == "Autorização São João"
            assert normalized_text.attrs['text_encoding']['output_encoding'] == 'UTF-8'
            normalized_text.to_file(Path(tmp) / 'acentos.gpkg', driver='GPKG', index=False)
            assert read_layer(Path(tmp) / 'acentos.gpkg').descricao.iloc[0] == "Autorização São João"
            summary = inspect_frame(read_layer(path))
            assert summary["area_ha"] > 0
            import pandas as pd
            import xlrd
            assert xlrd.__version__
            table_path=Path(tmp)/'coordenadas.xlsx'
            pd.DataFrame({'latitude':[-15.0],'longitude':[-55.0],'nome':['ação']}).to_excel(table_path,index=False)
            table_frame=read_layer(table_path)
            assert table_frame.geometry.iloc[0].geom_type=='Point' and table_frame.nome.iloc[0]=='ação'
            client = create_app(Path(tmp) / "catalog").test_client()
            assert client.get("/").status_code == 200
            assert client.get("/static/app.js").status_code == 200
            assert client.get("/static/workflows.js").status_code == 200
            from .monthly import setup, execute as monthly_execute
            from ..fluxos_v026 import dependencias
            assert client.get("/static/monthly.js").status_code == 200
            assert not dependencias.faltando()
            _, _, names, month = setup(Path(tmp))
            assert len(names) == 59
            assert not monthly_execute(Path(tmp), month, True)["changes"]
            from .current_recipes import CURRENT_RECIPES as RECIPES
            workflows = client.get("/api/workflows").json["workflows"]
            assert {w["id"] for w in workflows} == set(RECIPES)
            assert len([w for w in workflows if w.get('stage_kind')])==8
            assert {w["id"] for w in workflows if w["uf"] == "BRA"} >= {
                "bra_asv", "bra_ibama_embargo", "bra_icmbio_embargo",
                "bra_asv_filtered", "bra_asv_unused"}
            assert 'BRA — Federal' in client.get("/").get_data(as_text=True)
            folder = Path(__file__).parent
            assert (folder / "federal_rules.json").is_file()
            assert len(json.loads((folder / "legacy/manifest.json").read_text(encoding="utf-8"))) == 5
            assert len(client.get("/api/loads").json["library"]) == 29
            assert client.get("/api/library/ES/download").status_code == 200
            assert client.get("/api/db-settings").status_code == 200
            from .source_matching import identify
            detected = identify(dict(uf='BRA', source='Embargos IBAMA/PAMGIA', stage='original',
                filename='sinaflor_proj_externo_merge_a.shp', original=dict(
                    schema={c:'object' for c in ['uf','nu_autoriz','dt_valid_i','dt_valid_f']},
                    geometry_types={'Polygon':1})))
            assert detected['workflow'] == 'bra_asv' and detected['automatic']
            from .catalog import Catalog
            from .service import register
            from .library_engine import execute
            catalog = Catalog(Path(tmp) / "flow")
            source = frame.assign(n_proc_lic="1/2024", modalidade="teste")
            source.to_file(catalog.root / "base.gpkg", index=False)
            frame.to_file(catalog.root / "limite.gpkg", index=False)
            load = register(catalog, catalog.root / "base.gpkg", "teste", "MG")
            limit = register(catalog, catalog.root / "limite.gpkg", "limite", "MG", stage="reference")
            processed = execute(catalog, load, dict(workflow="mg_feam", inputs={"base": load["id"], "limite": limit["id"]}, dates={"base": "2026-09-01"}, acknowledge=True, repair=True, polygon_parts=True))
            assert processed["versions"][-1]["summary"]["records"] == 1
            auto_source = frame.assign(NUMERO_AUT="AI-123", TIPO="SUPRESSAO DE VEGETACAO", DATA_DO_AU="2024-01-02")
            auto_source.to_file(catalog.root / "auto.gpkg", index=False)
            auto = register(catalog, catalog.root / "auto.gpkg", "Autos SIGA", "MT")
            frame.to_file(catalog.root / "limite_mt.gpkg", index=False)
            auto_limit = register(catalog, catalog.root / "limite_mt.gpkg", "limite", "MT", stage="reference")
            processed_auto = execute(catalog, auto, dict(workflow="v026_mt_autos_poligonos", inputs={"base":auto["id"],"limite":auto_limit["id"]}, dates={"base":"2026-09-01"}, acknowledge=True, repair=True, polygon_parts=True))
            auto_output = gpd.read_file(catalog.resolve(processed_auto["versions"][-1]["path"]))
            assert "infrac_dat" in auto_output and "aif_area" in auto_output and len(auto_output)==1
            from .publication_target import target
            assert target(auto, processed_auto['versions'][-1])['view'] == 'mt_autos_infracao_atual'
            engine_from_url("postgresql+psycopg://user:dummy@localhost/test").dispose()
            from .connection import ConnectionSettings
            settings = ConnectionSettings(Path(tmp))
            url, profile = settings.candidate({"host": "localhost", "database": "test", "username": "app", "password": "sintetica-á@123"})
            settings.apply(url, profile)
            restored = ConnectionSettings(Path(tmp))
            assert restored.active_url.password == "sintetica-á@123"
            assert "sintetica" not in settings.path.read_text(encoding="utf-8")
            from urllib.request import urlopen
            server = LocalServer(Path(tmp) / "server", Updates(Path(tmp)))
            probe = server.app.test_client()
            assert probe.get("/api/desktop-updates").json["version"] == __version__
            assert probe.post("/api/desktop-updates").status_code == 403
            server.start()
            try:
                with urlopen(server.url + "/api/loads", timeout=10) as response:
                    assert json.load(response)["loads"] == []
            finally:
                server.stop()
            result = {"ok": True, "version": __version__, "checks": ["Tk", "GPKG leitura/gravação", "CRS/área", "Flask/templates/static", "Fluxos: catálogo, interface e execução sintética", "driver psycopg", "servidor HTTP e encerramento", "DPAPI e restauração da conexão"], "area_ha": summary["area_ha"]}
    except Exception as exc:
        result = {"ok": False, "error_type": type(exc).__name__, "message": str(exc)}
    Path(destination).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--smoke-test":
        smoke_test(sys.argv[2])
        return
    home = desktop_home()
    if home is None:
        return
    os.chdir(home)
    root = tk.Tk()
    Desktop(root, home)
    root.mainloop()


if __name__ == "__main__":
    main()
