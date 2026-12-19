"""Relatório de controle de cada execução: planilha e painel (HTML), sem dados pessoais.

Equivale à aba "Controle-Histórico" das planilhas de controle do ICV: para cada fluxo,
os arquivos de entrada, o número de registros na base original e na base processada, a
área e os registros descartados (com o motivo). O histórico de todas as execuções fica em
`historico_controle.csv`, na pasta acima da pasta de saída, e o painel compara cada fluxo
com a execução anterior de outra data-base (normalmente o mês anterior).
"""

import csv
import html
import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

log = logging.getLogger("icv")

COLUNAS = ["UF", "Tema", "Geometria", "Fluxo", "Fonte", "Data-base", "Arquivos de entrada",
           "Registros base original", "Arquivo processado", "Registros base processada", "Área (ha)",
           "Outras saídas", "Descartados", "Situação", "Observação", "Script original"]


def _linha(r):
    res = r.get("resumo") or {}
    entradas = res.get("entradas", [])
    saidas = res.get("saidas", [])
    principal = saidas[0] if saidas else {}
    descartes = res.get("descartes", {})
    return {
        "UF": r["uf"], "Tema": r["tema"], "Geometria": r["geometria"], "Fluxo": r["nome"],
        "Fonte": r["fonte"], "Data-base": r["data_base"],
        "Arquivos de entrada": "; ".join(e["arquivo"] for e in entradas),
        "Registros base original": sum(e["registros"] for e in entradas) if entradas else None,
        "Arquivo processado": principal.get("arquivo"),
        "Registros base processada": principal.get("registros"),
        "Área (ha)": round(principal["area_ha"], 2) if principal.get("area_ha") is not None else None,
        "Outras saídas": "; ".join(f"{s['arquivo']}: {s['registros']}" for s in saidas[1:]),
        "Descartados": "; ".join(f"{k}: {v}" for k, v in descartes.items()),
        "Situação": r["status"] if r["status"] in ("ok", "pulado") else "erro",
        "Observação": r.get("erro") or "",
        "Script original": r["script"],
    }


def _historico(pasta_saida, tabela, quando):
    """Acrescenta a execução ao histórico e devolve a tabela com a execução anterior de cada fluxo."""
    caminho = Path(pasta_saida).resolve().parent / "historico_controle.csv"
    anterior = pd.DataFrame()
    if caminho.exists():
        try:
            anterior = pd.read_csv(caminho, sep=";", dtype=str, encoding="utf-8-sig")
        except Exception:  # histórico ilegível não impede o relatório
            anterior = pd.DataFrame()
    novos = tabela[tabela["Situação"] == "ok"][["Fluxo", "Data-base", "Registros base original",
                                                  "Registros base processada", "Área (ha)"]].copy()
    novos.insert(0, "Execução", quando)
    novo_arquivo = not caminho.exists()
    try:
        novos.to_csv(caminho, sep=";", index=False, mode="a", header=novo_arquivo, encoding="utf-8-sig")
    except PermissionError:
        log.warning("  historico_controle.csv está aberto em outro programa; histórico não atualizado.")
    if anterior.empty:
        return {}
    # para cada fluxo, a execução mais recente com data-base diferente da atual
    ref = {}
    atuais = dict(zip(tabela["Fluxo"], tabela["Data-base"].astype(str)))
    for _, h in anterior.iterrows():
        f = h.get("Fluxo")
        if f in atuais and str(h.get("Data-base")) != atuais[f]:
            if f not in ref or str(h.get("Data-base")) > str(ref[f].get("Data-base")):
                ref[f] = h
    return ref


def _numero(v):
    try:
        return f"{int(float(v)):,}".replace(",", ".")
    except (TypeError, ValueError):
        return "–"


def _variacao(atual, anterior):
    try:
        a, b = float(atual), float(anterior)
    except (TypeError, ValueError):
        return ""
    if b == 0:
        return ""
    d = (a - b) / b * 100
    return f"{d:+.1f}%".replace(".", ",")


def _painel(tabela, ref, quando, caminho):
    ok = int((tabela["Situação"] == "ok").sum())
    erro = int((tabela["Situação"] == "erro").sum())
    pulado = int((tabela["Situação"] == "pulado").sum())
    processados = tabela.loc[tabela["Situação"] == "ok", "Registros base processada"].fillna(0).sum()
    linhas = []
    for _, r in tabela.sort_values(["Situação", "UF", "Tema", "Fluxo"], ascending=[False, True, True, True]).iterrows():
        h = ref.get(r["Fluxo"])
        ant = _numero(h["Registros base processada"]) if h is not None else "–"
        var = _variacao(r["Registros base processada"], h["Registros base processada"]) if h is not None else ""
        cls = {"ok": "ok", "pulado": "pulado"}.get(r["Situação"], "erro")
        obs = r["Descartados"] if cls == "ok" else r["Observação"]
        linhas.append(
            f"<tr class='{cls}'><td>{html.escape(str(r['UF']))}</td><td>{html.escape(r['Tema'])}</td>"
            f"<td>{html.escape(r['Geometria'])}</td><td><code>{html.escape(r['Fluxo'])}</code></td>"
            f"<td>{html.escape(str(r['Data-base']))}</td>"
            f"<td class='n'>{_numero(r['Registros base original'])}</td>"
            f"<td class='n'>{_numero(r['Registros base processada'])}</td>"
            f"<td class='n'>{_numero(r['Área (ha)'])}</td>"
            f"<td class='n'>{ant}</td><td class='n'>{var}</td>"
            f"<td><span class='st {cls}'>{r['Situação']}</span></td>"
            f"<td class='obs'>{html.escape(str(obs))[:300]}</td></tr>")
    pagina = f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Controle de execução – embargos e ASVs</title>
<style>
:root{{--bg:#fff;--tx:#1d2125;--mu:#5f6b76;--li:#e3e7eb;--ok:#1e7b4a;--er:#b3261e;--hd:#f4f6f8}}
@media (prefers-color-scheme:dark){{:root{{--bg:#16191c;--tx:#e6e8ea;--mu:#9aa5ae;--li:#2b3035;--ok:#5cc18a;--er:#f28b82;--hd:#1f2327}}}}
body{{margin:0;padding:24px 16px;font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--tx)}}
h1{{font-size:20px;margin:0 0 4px}} p.sub{{color:var(--mu);margin:0 0 20px}}
.resumo{{display:flex;gap:28px;flex-wrap:wrap;margin-bottom:20px}}
.resumo div b{{display:block;font-size:22px}} .resumo div span{{color:var(--mu)}}
.tab{{overflow-x:auto}} table{{border-collapse:collapse;width:100%;min-width:980px}}
th,td{{padding:6px 8px;border-bottom:1px solid var(--li);text-align:left;vertical-align:top}}
th{{background:var(--hd);font-weight:600;position:sticky;top:0}} td.n{{text-align:right;white-space:nowrap}}
td:nth-child(5){{white-space:nowrap}} td.obs{{color:var(--mu);font-size:12px;max-width:360px}} code{{font-size:12px}}
.st{{font-size:12px;font-weight:600}} .st.ok{{color:var(--ok)}} .st.erro{{color:var(--er)}} .st.pulado{{color:var(--mu)}}
</style></head><body>
<h1>Controle de execução – embargos e ASVs</h1>
<p class="sub">Execução de {quando}. Contagens e áreas apenas; sem detentor nem CPF/CNPJ.
"Anterior" é a última execução do mesmo fluxo com outra data-base.</p>
<div class="resumo"><div><b>{ok}</b><span>fluxos concluídos</span></div>
<div><b>{erro}</b><span>fluxos com erro</span></div>
<div><b>{pulado}</b><span>pulados (falta base com histórico)</span></div>
<div><b>{_numero(processados)}</b><span>registros processados</span></div></div>
<div class="tab"><table><thead><tr><th>UF</th><th>Tema</th><th>Geometria</th><th>Fluxo</th><th>Data-base</th>
<th>Base original</th><th>Processados</th><th>Área (ha)</th><th>Anterior</th><th>Variação</th>
<th>Situação</th><th>Descartes / erro</th></tr></thead><tbody>
{''.join(linhas)}
</tbody></table></div></body></html>"""
    caminho.write_text(pagina, encoding="utf-8")


def gerar(resultados, pasta_saida):
    """Grava a planilha e o painel da execução. Uma falha aqui não afeta as saídas dos fluxos."""
    if not resultados:
        return
    quando = datetime.now()
    tabela = pd.DataFrame([_linha(r) for r in resultados], columns=COLUNAS)
    for col in ("Registros base original", "Registros base processada"):
        tabela[col] = tabela[col].astype("Int64")
    pasta = Path(pasta_saida)
    carimbo = f"{quando:%Y%m%d_%H%M}"
    ref = _historico(pasta, tabela, f"{quando:%Y-%m-%d %H:%M}")
    planilha_tab = tabela.copy()
    anteriores = [ref[f]["Registros base processada"] if f in ref else None for f in tabela["Fluxo"]]
    datas_ant = [ref[f]["Data-base"] if f in ref else None for f in tabela["Fluxo"]]
    planilha_tab.insert(planilha_tab.columns.get_loc("Área (ha)") + 1, "Data-base anterior", datas_ant)
    planilha_tab.insert(planilha_tab.columns.get_loc("Data-base anterior") + 1, "Processados anterior", anteriores)
    planilha_tab.insert(planilha_tab.columns.get_loc("Processados anterior") + 1, "Variação",
                        [_variacao(a, b) if b is not None else "" for a, b in
                         zip(tabela["Registros base processada"], anteriores)])
    colunas = list(planilha_tab.columns)
    try:
        import openpyxl  # noqa: F401
        planilha = pasta / f"controle_{carimbo}.xlsx"
        with pd.ExcelWriter(planilha, engine="openpyxl") as w:
            planilha_tab.to_excel(w, sheet_name="Controle", index=False)
            folha = w.sheets["Controle"]
            for i, col in enumerate(colunas, 1):
                largura = min(max([len(col)] + [len(str(v)) for v in planilha_tab[col].astype(object).fillna("")]) + 2, 60)
                folha.column_dimensions[folha.cell(1, i).column_letter].width = largura
            folha.freeze_panes = "A2"
    except ImportError:
        planilha = pasta / f"controle_{carimbo}.csv"
        planilha_tab.to_csv(planilha, sep=";", index=False, encoding="utf-8-sig", quoting=csv.QUOTE_MINIMAL)
    painel = pasta / "painel_controle.html"
    _painel(tabela, ref, f"{quando:%d/%m/%Y %H:%M}", painel)
    log.info("Relatório de controle: %s e %s", planilha.name, painel.name)
