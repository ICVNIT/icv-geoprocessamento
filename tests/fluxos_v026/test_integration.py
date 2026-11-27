import pandas as pd
from icv_geo.fluxos_v026 import cli, comum


def test_missing_section_is_reported_and_next_flow_runs(tmp_path, monkeypatch):
    config = tmp_path / "config.toml"
    config.write_text('[geral]\npasta_saida = "saidas"\n[br_ibama_embargos]\ndata_base = "2026-09-01"\n', encoding="utf-8")
    calls = []
    monkeypatch.setattr(cli, "executar_fluxo", lambda name, *args: calls.append(name) or [])
    original = config.read_bytes()
    assert cli.main(["--config", str(config), "--fluxo", "mt_asvs", "--fluxo", "br_ibama_embargos"]) == 1
    assert calls == ["br_ibama_embargos"]
    report = pd.read_excel(next((tmp_path / "saidas").glob("controle_*.xlsx")))
    assert dict(zip(report["Fluxo"], report["Situação"])) == {"mt_asvs": "erro", "br_ibama_embargos": "ok"}
    assert config.read_bytes() == original
    assert (tmp_path / "saidas/painel_controle.html").exists()


def test_repeated_cli_resets_input_index(tmp_path, monkeypatch):
    config = tmp_path / "config.toml"
    config.write_text('[geral]\npasta_saida = "saidas"\n[br_ibama_embargos]\ndata_base = "2026-09-01"\n', encoding="utf-8")
    monkeypatch.setattr(comum, "_INDICE", [("stale", "old", None)])
    seen = []
    monkeypatch.setattr(cli, "executar_fluxo", lambda *args: seen.append(comum._INDICE) or [])
    assert cli.main(["--config", str(config), "--todos"]) == 0
    assert seen == [None]
