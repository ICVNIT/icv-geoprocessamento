# ICV · Gestão de bases geoespaciais

**Instituto Centro de Vida (ICV) · MapBiomas Alerta Fase 2 / IAMAP**

Aplicação local para preparar e acompanhar bases estaduais e federais de autorizações de supressão de vegetação (ASVs), embargos e autos de infração. A equipe pode comparar os dados recebidos com os resultados do processamento, conferir alterações no mapa e acompanhar as cargas por mês.

[**Baixar para Windows**](https://github.com/ICVNIT/icv-geoprocessamento/releases/latest) · [Primeiros passos](#primeiros-passos) · [Metodologia](#metodologia) · [Segurança](SECURITY.md)

> **Em validação pelo ICV.** Os fluxos estão disponíveis para testes. A homologação dos resultados depende da conferência de cada fonte.

![Visão geral com nove cargas de demonstração, filtros por mês, fonte e estado e atalhos para revisão](docs/imagens/visao-geral.png)

*Painel da versão 0.3.33 com dados fictícios de Goiás, Mato Grosso e Minas Gerais.*

## Primeiros passos

1. Em [Versões publicadas](https://github.com/ICVNIT/icv-geoprocessamento/releases/latest), baixe o arquivo **ICV_desktop_v…_completo.zip** na seção **Assets**.
2. Extraia todo o ZIP para uma pasta com permissão de escrita. Mantenha a pasta `_internal` ao lado de `ICV_Gestao_de_Bases.exe`. O pacote já inclui o Python.
3. Abra o executável. Se já tiver um acervo, clique em **Selecionar acervo existente** e escolha a pasta que contém `catalog.sqlite`. Clique em **Iniciar aplicação** para abrir o painel no navegador.
4. Em **Bases e cargas**, escolha **Importar base** para uma camada ou **Importar em lote** para várias. Informe o mês de referência e confira a fonte e a data de obtenção.
5. Em **Validação**, filtre por mês, fonte ou estado. **Revalidar pendentes** repete a conferência. **Validar e reparar todas** trata as entradas filtradas. Use **Selecionar bases** para limitar a ação a parte da fila.
6. Confira a prévia do fluxo específico antes de salvar o resultado. Em **Relatórios**, compare as quantidades e áreas antes e depois.

**Rotina mensal por pastas.** Para executar ASVs e embargos com a biblioteca 0.3.6, use **Bases e cargas → Rotina mensal**. Copie os arquivos para a pasta da UF em `rotina/bases`, os federais para `BR` e os históricos para `historico`. Revise `pasta_saida` e as datas de obtenção em `rotina/config.toml`. O modelo inicial usa setembro de 2026. Confira os nomes antes de executar. A rotina move versões substituídas para `_anteriores`. Se a identificação for ambígua, confira se a base padrão anterior ainda está na pasta. Consulte os arquivos SHP e GeoPackage, o painel e os logs em `rotina/saidas/AAAA-MM`. A rotina registra as saídas no acervo. Em **Relatórios → Relatórios e etapas nacionais**, selecione versões de ASVs ou embargos do mesmo mês para gerar Excel e painel, consolidar ou integrar ao histórico. A seleção pode combinar as três formas de importação. O envio ao PostgreSQL continua manual.

**Retomar um lote.** Na janela de importação, use **Continuar fluxos pendentes**. Se a aplicação tiver sido fechada, selecione o mesmo acervo e escolha **Importar em lote → Retomar lote pelo CSV**. Use o resumo original baixado pelo painel. Confira as autorizações de separação de geometrias e de preservação de textos antes de continuar.

Na importação individual ou em lote, o reparo de geometrias e o aproveitamento das partes poligonais vêm ativados. Separar registros sem geometria utilizável exige uma escolha explícita. O original fica preservado. A cópia de validação pode ser baixada nos detalhes da entrada e não substitui o resultado do fluxo.

O painel funciona no próprio computador. O PostgreSQL é opcional para a conferência local. Para enviar resultados, instale o PostgreSQL com PostGIS separadamente ou use um servidor existente e configure a conexão em **Configurações**.

**Atualizações e acervo.** Abra sempre o executável da pasta principal. Ele consulta as versões publicadas no GitHub ao iniciar. Quando uma atualização estiver pronta, reabra a aplicação. Faça backup do acervo antes de trocar de pasta ou computador.

## Metodologia

A **Biblioteca** organiza os fluxos por tema, abrangência e geometria. Selecione a UF ou **BRA** para consultar as entradas exigidas. Os scripts de referência permitem examinar as regras de origem. A aplicação executa as implementações em Python.

![Biblioteca com filtros para pontos e polígonos, fluxos por tema e referências geográficas do IBGE](docs/imagens/biblioteca.png)

| Etapa | O que conferir |
| --- | --- |
| Entrada | O acervo preserva o original. A validação verifica o sistema de coordenadas, as geometrias, os campos e a codificação. |
| Processamento | Cada fonte tem regras próprias de filtragem e tratamento espacial. Os limites estaduais e nacional são do IBGE 2024. A referência de biomas é a camada `lm_bioma_250` do IBGE 2019. |
| Conferência | A prévia permite comparar geometrias originais e processadas e localizar reparos. Em bases grandes, o mapa pode exibir uma amostra. Os indicadores usam a base completa e sinalizam áreas parciais. |
| Área e saída | As áreas são calculadas em Albers sobre SIRGAS 2000. A soma por feição pode incluir sobreposições. Os resultados finais dos fluxos são exportados em SIRGAS 2000 (EPSG:4674). |

## Arquitetura e reprodução

O painel web local usa Flask e Waitress. O processamento vetorial usa GeoPandas, Shapely e pyproj. O catálogo SQLite registra as cargas no acervo local. No PostgreSQL/PostGIS, os resultados são organizados por tema, com histórico por competência e consultas por UF, como `icv.mt_asvs_atual`.

<details>
<summary><strong>Executar pelo código-fonte e testar uma interseção</strong></summary>

No Windows, instale Python 3.11 ou superior. Na raiz do projeto, execute `Instalar_dashboard.cmd` uma vez. Para abrir o painel, execute `Abrir_dashboard.cmd`.

Para testar o processamento vetorial sem banco de dados, execute no PowerShell, na raiz do projeto, após a instalação.

```powershell
.\.venv\Scripts\icv-geo.exe batch examples/batch.json
```

O [exemplo sintético](examples/batch.json) cruza dois quadrados de 100 m de lado em SIRGAS 2000 / UTM 21S. A interseção esperada é de **0,50 ha**. Confira o arquivo `intersection.gpkg` na pasta indicada pelo comando. Este teste verifica a operação de interseção isoladamente.

Consulte o [exemplo de configuração dos fluxos](examples/config_fluxos_v031.toml) e os [testes automatizados](tests/) para explorar outras rotinas.

</details>

## Segurança

Use dados fictícios em demonstrações públicas. Mantenha o acervo, as credenciais e os relatórios reais fora do repositório. Consulte a [política de segurança](SECURITY.md) para comunicar uma vulnerabilidade por canal privado.
