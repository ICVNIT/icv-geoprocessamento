"""Executa os fluxos de embargos e ASVs a partir do arquivo de configuração.

Exemplos (no Anaconda Prompt, com o ambiente ativado):

    python executar.py --listar
    python executar.py --config config.toml --fluxo br_ibama_embargos
    python executar.py --config config.toml --fluxo mt_embargos --fluxo mt_asvs
    python executar.py --config config.toml --todos

O --todos roda primeiro os fluxos dos estados e federais, depois as consolidações nacionais
(scripts 00), que usam as saídas gravadas pelos fluxos, e por último a integração com o histórico
(scripts 01/02 - Integração), para as seções que estiverem no config.
"""

import argparse
import csv
import logging
import sys
import tomllib
from datetime import datetime
from pathlib import Path

from . import dependencias

# confere as bibliotecas antes de importar o resto do programa (oferece instalar o que faltar)
if __name__ == "__main__" and not dependencias.verificar():  # não repete nos processos paralelos
    sys.exit(1)

from . import comum, relatorio as relatorio_controle  # noqa: E402
from .consolidacao import CONSOLIDACOES, executar_consolidacao  # noqa: E402
from .integracao import INTEGRACOES, BaseAusente, executar_integracao  # noqa: E402
from . import padronizacao  # noqa: E402
from . import fluxos as fluxos_mod  # noqa: E402
from .fluxos import FLUXOS, executar_fluxo, nomes_entradas  # noqa: E402


def configurar_log(pasta_saida):
    pasta_logs = Path(pasta_saida) / "logs"
    pasta_logs.mkdir(parents=True, exist_ok=True)
    arquivo = pasta_logs / f"execucao_{datetime.now():%Y%m%d_%H%M%S}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)-7s %(message)s",
                        handlers=[logging.FileHandler(arquivo, encoding="utf-8"), logging.StreamHandler(sys.stdout)])
    return pasta_logs


def gravar_relatorio(pasta_logs, nome, relatorio):
    """Relatório por fluxo: contagens de cada etapa (sem dados pessoais)."""
    if not relatorio:
        return
    campos = sorted({k for linha in relatorio for k in linha if k != "etapa"})
    caminho = pasta_logs / f"relatorio_{nome}_{datetime.now():%Y%m%d_%H%M%S}.csv"
    with open(caminho, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, ["etapa"] + campos, delimiter=";")
        w.writeheader()
        w.writerows(relatorio)


def resolver_caminhos(config, base):
    """Caminhos relativos no config (ex.: 'bases\\GO\\arquivo.zip') valem a partir da pasta do config."""
    def r(v):
        if isinstance(v, list):
            return [r(x) for x in v]
        return str(base / v.replace("\\", "/")) if isinstance(v, str) and not Path(v).is_absolute() else v
    geral = config.get("geral", {})
    for chave in ("pasta_saida", "pasta_bases"):
        if chave in geral:
            geral[chave] = r(geral[chave])
    for nome, secao in config.items():
        if nome in FLUXOS:
            for chave in set(nomes_entradas(FLUXOS[nome])) & set(secao):
                secao[chave] = r(secao[chave])
        elif nome in CONSOLIDACOES and "extras" in secao:
            secao["extras"] = r(secao["extras"])
        elif nome in INTEGRACOES:
            for chave in ("historico", "atual"):
                if chave in secao:
                    secao[chave] = r(secao[chave])


def _info(nome, cfg):
    if nome in INTEGRACOES:
        i = INTEGRACOES[nome]
        return dict(uf="BR", tema="embargos" if "embargos" in nome else "asvs", geometria=i["geo"],
                    script=i["script"], fonte="integração com o histórico", data_base="")
    if nome in CONSOLIDACOES:
        c = CONSOLIDACOES[nome]
        return dict(uf="BR", tema=c["tema"], geometria=c["geo"], script=c["script"],
                    fonte="consolidação nacional", data_base="")
    f = FLUXOS[nome]
    return dict(uf=f["uf"], tema=f["tema"], script=f["script"],
                geometria="ponto" if any(r["pontos"] for r in f["ramos"]) else "poligono",
                fonte=", ".join(dict.fromkeys(r["source"] for r in f["ramos"])),
                data_base=str(cfg.get("data_base", "")))


def main(argv=None):
    p = argparse.ArgumentParser(description="Fluxos ICV de embargos e ASVs (tradução do ModelBuilder).")
    p.add_argument("--config", default="config.toml", help="arquivo de configuração (padrão: config.toml)")
    p.add_argument("--fluxo", action="append", help="nome do fluxo; pode repetir")
    p.add_argument("--todos", action="store_true", help="executa todos os fluxos configurados")
    p.add_argument("--listar", action="store_true", help="lista os fluxos disponíveis")
    p.add_argument("--padronizar", action="store_true",
                   help="só dá o nome padrão aos arquivos novos de bases\\<UF> (sem rodar os fluxos)")
    a = p.parse_args(argv)

    if a.listar:
        for nome, f in FLUXOS.items():
            entradas = ", ".join(dict.fromkeys(nomes_entradas(f)))
            fora = "  [fora da rotina mensal]" if f.get("fora_da_rotina") else ""
            print(f"{nome:27} {f['uf']:3} entradas: {entradas:42} {f['script']}{fora}")
        for nome, c in CONSOLIDACOES.items():
            print(f"{nome:27} BR  consolidação nacional (usa as saídas dos fluxos)  {c['script']}")
        for nome, i in INTEGRACOES.items():
            print(f"{nome:31} BR  integração com o histórico (entradas: historico, atual)  {i['script']}")
        return 0

    with open(a.config, "rb") as arq:
        config = tomllib.load(arq)
    resolver_caminhos(config, Path(a.config).resolve().parent)
    geral = config.get("geral", {})
    pasta_saida = geral.get("pasta_saida")
    if not pasta_saida:
        sys.exit("Informe [geral] pasta_saida no arquivo de configuração.")
    versao_mapbiomas = geral.get("gerar_versao_mapbiomas", True)
    comum.GERAR_GEOPACKAGE = geral.get("gerar_geopackage", True)
    fluxos_mod.INCLUIR_SOURCE_ACTION = geral.get("incluir_source_action", False)
    comum._INDICE = comum._PARTES = None
    comum.PASTA_BASES = geral.get("pasta_bases")

    if a.padronizar and not (a.todos or a.fluxo):
        configurar_log(pasta_saida)
        linhas = padronizacao.padronizar(config, FLUXOS, Path(pasta_saida) / "logs")
        if not linhas:
            print("Nenhum arquivo novo nas pastas dos estados: todos já estão com o nome do config.")
        return 0

    if a.todos:
        # fluxos marcados como fora da rotina mensal só rodam se pedidos por --fluxo
        nomes = ([n for n in FLUXOS if n in config and not FLUXOS[n].get("fora_da_rotina")]
                 + [n for n in CONSOLIDACOES if n in config] + [n for n in INTEGRACOES if n in config])
    elif a.fluxo:
        nomes = a.fluxo
    else:
        sys.exit("Use --fluxo NOME, --todos ou --listar.")
    desconhecidos = [n for n in nomes if n not in FLUXOS and n not in CONSOLIDACOES and n not in INTEGRACOES]
    if desconhecidos:
        sys.exit(f"Fluxos desconhecidos: {desconhecidos}. Use --listar.")

    pasta_logs = configurar_log(pasta_saida)
    return int(any(x["status"] == "erro" for x in executar(config, nomes, pasta_saida, pasta_logs, versao_mapbiomas)))


def executar(config, nomes, pasta_saida, pasta_logs, versao_mapbiomas=True, progresso=None, renomear=True, entradas=None, anteriores=None):
    log = logging.getLogger("icv")
    if renomear and any(n in FLUXOS for n in nomes):
        # arquivos novos em bases\<UF> com nome diferente do config recebem o nome padrão
        padronizacao.padronizar(config, FLUXOS, pasta_logs)
    erros, pulados = [], []
    resultados = list(anteriores or [])
    for i, nome in enumerate(nomes):
        if progresso:
            progresso(nome, i, len(nomes))
        if nome not in config and nome in CONSOLIDACOES:
            config[nome] = {}  # consolidação sem bases extras
        comum.iniciar_resumo()
        item = dict(nome=nome, **_info(nome, config.get(nome, {})), status="ok", erro="")
        if nome not in config:
            log.error("%s: seção [%s] ausente no arquivo de configuração.", nome, nome)
            erros.append(nome)
            resultados.append(dict(item, status="erro", erro="Seção ausente", resumo={}))
            continue
        try:
            if nome in INTEGRACOES:
                relatorio = executar_integracao(nome, config[nome], pasta_saida, versao_mapbiomas)
            elif nome in CONSOLIDACOES:
                relatorio = executar_consolidacao(nome, config[nome], pasta_saida, versao_mapbiomas,
                                                   entradas=(entradas or {}).get(nome))
            else:
                relatorio = executar_fluxo(nome, config[nome], pasta_saida, versao_mapbiomas)
            item["etapas"] = relatorio
            gravar_relatorio(pasta_logs, nome, relatorio)
        except BaseAusente as exc:  # base com histórico ainda não recebida: pula, com aviso
            log.warning("%s: pulado — %s. Quando a base estiver em bases\\historico, ele roda.", nome, exc)
            pulados.append(nome)
            item.update(status="pulado", erro=f"pulado: {exc}")
        except Exception as exc:  # um fluxo com erro não interrompe os demais
            log.exception("%s: erro — %s", nome, exc)
            erros.append(nome)
            item.update(status="erro", erro=str(exc).split("\n")[0][:300])
        item["resumo"] = {k: (list(v) if isinstance(v, list) else dict(v)) for k, v in comum.RESUMO.items()}
        resultados.append(item)
    try:
        relatorio_controle.gerar(resultados, pasta_saida)
    except Exception as exc:  # o relatório nunca impede a entrega das bases
        log.warning("Relatório de controle não gerado: %s", exc)
    if pulados:
        log.warning("Pulados por falta da base com histórico: %s", ", ".join(pulados))
    if erros:
        log.error("Fluxos com erro: %s (detalhes no log)", ", ".join(erros))
    log.info("Concluído: %d fluxo(s).", len(nomes))
    return resultados


if __name__ == "__main__":
    sys.exit(main())
