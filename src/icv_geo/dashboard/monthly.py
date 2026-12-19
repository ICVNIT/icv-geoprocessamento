"""Rotina por pastas do ICV, isolada das cargas registradas no catálogo."""
import hashlib
import logging
import os
import re
import tomllib
from datetime import datetime
from pathlib import Path
from threading import Lock

from flask import jsonify, request

from ..fluxos_v026 import cli, comum, dependencias, fluxos, padronizacao
from .progress import report
from . import rounds
from .catalog import Catalog

_LOCK = Lock()


def setup(acervo):
    root = acervo.resolve() / "rotina"
    path = root / "config.toml"
    bases = root / "bases"
    out = root / "saidas"
    for folder in (root, bases, out, bases / "historico"):
        if folder.resolve() != folder:
            raise ValueError("Use pastas locais dentro do acervo para a rotina mensal.")
        folder.mkdir(exist_ok=True)
    if not path.exists():
        with path.open("xb") as fp:
            fp.write(Path(cli.__file__).with_name("config.toml").read_bytes())
    if path.resolve() != path:
        raise ValueError("Confira o config.toml na pasta da rotina.")
    try:
        config = tomllib.loads(path.read_text("utf-8-sig"))
    except (ValueError, UnicodeError) as exc:
        raise ValueError(f"Revise o arquivo config.toml da rotina. {exc}") from exc
    general = config.get("geral", {})
    month = str(general.get("pasta_saida", "")).replace("\\", "/")
    if general.get("pasta_bases") != "bases" or not re.fullmatch(r"saidas/\d{4}-(0[1-9]|1[0-2])", month):
        raise ValueError("Use pasta_bases = 'bases' e pasta_saida = 'saidas/AAAA-MM' em config.toml.")
    cli.resolver_caminhos(config, root)
    names = [n for n, f in cli.FLUXOS.items() if n in config and not f.get("fora_da_rotina")
             and f["tema"] in ("embargos", "asvs")]
    names += [n for n in (*cli.CONSOLIDACOES, *cli.INTEGRACOES) if n in config]
    if not names:
        raise ValueError("Configure pelo menos um fluxo mensal de ASVs ou embargos.")
    for name in names:
        fields = (cli.nomes_entradas(cli.FLUXOS[name]) if name in cli.FLUXOS
                  else ("historico", "atual", "extras"))
        for field in fields:
            values = config[name].get(field, [])
            for value in values if isinstance(values, list) else [values]:
                file = Path(value)
                if not file.is_relative_to(bases) or ".." in file.parts or file.parent.resolve() != file.parent:
                    raise ValueError(f"Revise o caminho de {name} em config.toml. Use a pasta bases.")
    for entry in padronizacao.entradas({n: config[n] for n in names}, cli.FLUXOS):
        entry["pasta"].mkdir(parents=True, exist_ok=True)
    return root, config, names, month.split("/")[1]


def revision(config):
    return hashlib.sha256(repr(config).encode("utf8")).hexdigest()


def execute(acervo, month, preview, expected=None, *, selected=None, action="history"):
    with _LOCK:
        root, config, names, configured = setup(acervo)
        if expected is not None and expected != revision(config):
            raise ValueError("A configuração mudou. Atualize as datas e confira antes de continuar.")
        catalog = Catalog(acervo)
        if action not in ("report", "consolidate", "history", "folders"):
            raise ValueError("Selecione uma etapa válida.")
        if not isinstance(month, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
            raise ValueError("Informe a competência.")
        if action == "folders" and (not selected or configured != month or preview):
            raise ValueError("A competência do config.toml precisa coincidir com a seleção.")
        groups, prior = {}, []
        if selected is not None:
            groups, prior, names = rounds.plan(catalog, month, selected, action)
            for n in names:
                if n in cli.INTEGRACOES:
                    if not config.get(n, {}).get("historico"):
                        raise ValueError("Configure o histórico de " + n)
                    config[n].pop("atual", None)
                else:
                    config[n] = {}
        elif action != "history":
            names = [n for n in names if n in cli.FLUXOS or (action == "consolidate" and n in cli.CONSOLIDACOES)]
        if selected is None and month != configured:
            raise ValueError("A competência mudou. Feche e abra a rotina para conferir as datas.")
        missing = dependencias.faltando()
        if missing:
            raise ValueError("Instalação incompleta. Reinstale o pacote com " + ", ".join(p for _, p, _ in missing))
        general = config["geral"]
        bases = root / "bases"
        if any(p.is_symlink() or getattr(p, "is_junction", lambda: False)() for p in bases.rglob("*")):
            raise ValueError("Use cópias locais dos arquivos, sem atalhos ou links na pasta bases.")
        if action == "folders":
            return rounds.copy_inputs(catalog, config, month, selected, bases)
        output = root / "saidas" / month / datetime.now().strftime("%d_%H%M%S_%f")
        if output.resolve() != output:
            raise ValueError("Confira a pasta de saídas.")
        logs = output / "logs"
        if not preview:
            if selected is None and not any(p.is_file() and "_anteriores" not in p.parts for p in bases.rglob("*")):
                raise ValueError("Copie as bases para as pastas antes de executar.")
            logs.mkdir(parents=True)
        previous = (comum.PASTA_BASES, comum._INDICE, comum._PARTES, comum.GERAR_GEOPACKAGE,
                    fluxos.INCLUIR_SOURCE_ACTION, comum.RESUMO, comum.DESCARTES)
        observer = comum.INSPECIONAR.set(rounds.observe)
        logger = logging.getLogger("icv")
        level = logger.level
        handler = None
        try:
            comum.PASTA_BASES = str(bases)
            comum._INDICE = comum._PARTES = None
            comum.RESUMO, comum.DESCARTES = {}, []
            comum.GERAR_GEOPACKAGE = True
            fluxos.INCLUIR_SOURCE_ACTION = general.get("incluir_source_action", False)
            if not preview:
                handler = logging.FileHandler(logs / "execucao.log", encoding="utf8")
                handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
                logger.addHandler(handler)
                logger.setLevel(logging.INFO)
            report("Conferindo geometria e campos dos arquivos")
            changes = [] if selected is not None else padronizacao.padronizar({n: config[n] for n in names}, cli.FLUXOS,
                                               None if preview else logs, aplicar=not preview)
            if preview:
                return dict(changes=changes)
            rows = cli.executar(config, names, output, logs, general.get("gerar_versao_mapbiomas", True),
                                progresso=report, renomear=False, entradas=groups, anteriores=prior)
            rounds.sync(catalog, rows[len(prior):], output, month, selected or [])
            return dict(changes=changes, output=str(output),
                        results=[{k: r.get(k) for k in ("nome", "status", "erro", "load")} for r in rows])
        finally:
            comum.INSPECIONAR.reset(observer)
            if handler:
                logger.removeHandler(handler)
                handler.close()
                logger.setLevel(level)
            (comum.PASTA_BASES, comum._INDICE, comum._PARTES, comum.GERAR_GEOPACKAGE,
             fluxos.INCLUIR_SOURCE_ACTION, comum.RESUMO, comum.DESCARTES) = previous


def attach(app, catalog, jobs, lock):
    @app.post("/api/monthly/<action>")
    def monthly_action(action):
        data = request.get_json()
        if action == "choices":
            return jsonify(rows=rounds.choices(catalog, data.get("month")))
        if action in ("preview", "run", "selected"):
            if action != "preview" and data.get("confirm") is not True:
                raise ValueError("Confirme a organização das cópias e as datas antes de executar.")

            def operation():
                with lock:
                    return execute(catalog.root, data.get("month"), action == "preview", data.get("revision", ""),
                                   selected=data.get("refs", []) if action == "selected" else None,
                                   action=data.get("step", "history"))

            return jsonify(job_id=jobs.start(operation)), 202
        with lock:
            if action in ("folder", "results", "bases"):
                root = catalog.root.resolve() / "rotina"
                folder = {"folder": root, "results": root / "saidas", "bases": root / "bases"}[action]
                if folder.resolve() != folder or not folder.is_dir() or not hasattr(os, "startfile"):
                    raise ValueError(f"Abra a pasta manualmente. {folder}")
                os.startfile(str(folder))
                return jsonify(ok=True)
            if action != "info":
                raise ValueError("Operação desconhecida.")
            root, config, names, month = setup(catalog.root)
            return jsonify(folder=str(root), month=month, revision=revision(config), count=len(names),
                           dates=[f"{n} · {config[n].get('data_base') or 'sem data'}"
                                  for n in names if n in cli.FLUXOS])
