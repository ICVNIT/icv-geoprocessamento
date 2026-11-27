> Atualização desktop de 24/11/2026 — aplicação 0.3.16: os 51 fluxos estaduais e federais agora são executados pelo painel através de `library_engine.py`. A validação geométrica final, o acervo, a linhagem e a publicação existentes foram mantidos. Teste real de ASVs PI: 723 registros, zero geometrias inválidas após um reparo adicional na reprojeção final. As três consolidações permanecem somente na linha de comando. O diagnóstico abaixo registra a revisão inicial anterior à integração desktop; suas afirmações de painel não integrado foram superadas por esta atualização. Homologação das fontes e teste real de PostGIS permanecem pendentes.

# Revisão e integração dos fluxos ICV v0.2.6

Data: 24/11/2026.

## Resultado efetivamente entregue

O repositório anterior foi localizado em `icv-geoprocessamento`, HEAD `2fec8e5`, versão da aplicação 0.3.15, inicialmente sem modificações. Os três anexos da conversa foram recuperados e lidos diretamente; os caminhos `/mnt/data` foram materializados pelo aplicativo em arquivos temporários do Windows.

A biblioteca recebida foi integrada como `icv_geo.fluxos_v026`, com os 51 fluxos e as 3 consolidações, executável por `python -m icv_geo.fluxos_v026` ou pelo novo comando `icv-fluxos` após instalação. A configuração entregue foi incorporada apenas como `examples/fluxos_v026/config.example.toml`.

**A substituição do motor dos botões do painel NÃO foi realizada.** O painel permanece com seus 15 fluxos existentes. A integração entregue é por linha de comando; não equivale à migração integral do painel nem à homologação. Há contratos incompatíveis de catálogo, mapeamento de campos, datas por entrada, consentimento de reparo e rastreabilidade. Além disso, a execução real revelou uma geometria inválida na saída da nova biblioteca, enquanto o painel existente verifica geometrias depois da reprojeção final. A troca automática removeria essa proteção.

Nenhuma alteração foi publicada remotamente. Não houve alteração de credenciais, configurações locais, acervo, bases recebidas ou arquivos de `sources/`. As execuções ocorreram em diretórios novos de `tmp/`; nenhuma base de entrada foi sobrescrita. A versão 0.3.15 da aplicação foi mantida: 0.2.6 identifica a biblioteca recebida, não uma versão anterior da mesma aplicação.

## Comparação técnica

| Componente anterior | Entrega 0.2.6 | Tratamento |
|---|---|---|
| dashboard/recipes.py e workflows.py: 15 fluxos ligados ao catálogo | icv/fluxos.py: 51 fluxos com caminhos TOML, pontos, múltiplas bases e filtros | Novo motor incorporado em namespace próprio; contratos do painel preservados |
| dashboard/legacy_dates.py | icv/datas.py | Regras recebidas preservadas no novo motor; sem substituição cega das regras locais |
| dashboard/workflows.py e service.py | icv/comum.py | Operações recebidas preservadas; regressão da validação final documentada abaixo |
| Tratamento de PI integrado ao painel | icv/kml_pi.py | Módulo incorporado e testado com KML reais |
| Sem essas 3 consolidações no catálogo do painel | icv/consolidacao.py | Disponíveis na nova linha de comando |
| Relatórios e catálogo locais | icv/relatorio.py | Novo controle HTML/Excel e histórico CSV separado |
| database.py, dashboard/publication.py, connection.py e secrets_windows.py | Pacote recebido não contém PostGIS | Integrações anteriores preservadas; novo motor não publica automaticamente no banco |
| Limites IBGE e regras federais existentes | limites/ e regras_federais.json | 30 arquivos de limites/manifesto e regras federais idênticos por SHA-256; limites reutilizados |

A nota de entrega descreve reparo, Albers/SIRGAS 2000, buffer de 60 m, subtração geométrica de desembargos, seleção territorial sem recorte, padronização, filtros e exportação. O guia mantém preparações manuais do ES e de planilhas de pontos AM/AP/CE. A alegação de 46/54 fluxos executáveis e 15–20 minutos é dos documentos recebidos e **não foi revalidada integralmente nesta revisão**.

## Adaptações locais rastreáveis

- Imports do executor convertidos para o namespace do projeto; `main(argv=None)` permite teste e comando instalado.
- Caminho dos limites aponta para os recursos existentes, idênticos ao ZIP.
- Dependência `openpyxl>=3.1,<4` declarada; instalada e validada no ambiente local (3.1.5).
- JSON de regras incluído no pacote Python; exemplo TOML incluído no pacote de fontes.
- Correção de observabilidade: seção de configuração ausente agora aparece como erro no painel de controle, além do log; os demais fluxos continuam.
- Índice de busca de bases reiniciado a cada chamada do executor, evitando reutilizar referências de execução anterior no mesmo processo.

Os módulos de domínio recebidos, exceto o caminho dos limites em `comum.py`, foram mantidos sem alteração. `manifesto.json` contém hashes; `adaptacoes.patch` descreve adaptações ao ZIP; `repositorio.patch` contém a diferença dos arquivos preexistentes. Os novos arquivos estão no ZIP da integração.

## Validação executada

- Antes da integração: 145 testes da aplicação passaram; 1 teste PostGIS excluído.
- ZIP original: 15 testes passaram.
- Código integrado final: 162 testes passaram; 1 teste PostGIS excluído. Evidência: `testes.xml`.
- Os testes novos verificam geração do relatório Excel/HTML, continuidade após seção ausente e limpeza do índice de bases.
- Pacote wheel construído; verificação isolada do pacote listou 54 entradas e leu o limite do Piauí. O primeiro empacotamento pelo pip falhou no caminho temporário longo do Windows; a construção direta pelo backend terminou com sucesso.
- `git diff --check` sem erros.
- KML reais de `received_icv/PI_20261030/PI`: 723 ASVs e 1.117 embargos, ambos em EPSG:4674, sem geometrias nulas. As contagens coincidem com a nota recebida. Data-base 2026-09-01 usada como parâmetro de teste, não como confirmação da data de download dessas bases.
- Relatório Excel lido novamente e contagens confirmadas. Os testes unitários com a dependência instalada também validaram a geração nativa de Excel.

## Regressões e riscos observados

1. **Geometria final inválida em PI ASVs:** 1 de 723 no GeoPackage final. Embargos: 0 de 1.117. O módulo recebido repara antes da reprojeção final, mas não verifica/repara depois. Contagens iguais não demonstram equivalência espacial. Bloqueia a promoção desse motor ao painel até correção com rastreabilidade e revisão das áreas. Evidência em `pi-real-resumo.json`; saídas de teste preservadas em `tmp/v026-pi-real/saidas`.
2. **Textos longos no Shapefile:** GDAL emitiu avisos de truncamento a 254 bytes em descrições com acentos. O corte em 250 caracteres não garante caber no DBF UTF-8. GeoPackage deve ser conferido como saída sem essa limitação; não declarar equivalência textual entre formatos.
3. **Ausência de configuração omitida do relatório original:** corrigida e coberta por teste.
4. **Cache de busca reutilizado em chamadas sucessivas:** corrigido na linha de comando integrada e coberto por teste.
5. **Execução simultânea:** o motor recebido usa estado global para resumo, descartes, opções e índice de bases. Não deve ser conectado a requisições concorrentes do painel sem isolamento por processo ou refatoração.
6. **Seleção de bases pelo nome:** fallback pode escolher outro arquivo homônimo; usar caminhos explícitos e validar mês/versão. Inventário por nome não comprova que uma base é a correta.
7. **Reexecução no mesmo destino:** o executor recebido substitui saídas homônimas e consolidações procuram a data mais recente disponível. Use uma pasta nova por execução; não misture meses nem aponte para o acervo original. A integração não converteu esse comportamento em publicação transacional.

## Pendências de homologação

- PostGIS: `ICV_TEST_DATABASE_URL` ausente. Nenhum acesso a banco real foi tentado; testes não comprovam publicação espacial em banco. Preservação do código anterior não significa homologação da integração com as novas saídas.
- Pontos: teste sintético confirmou buffer de 60 m e descarte fora do limite; faltam contagens de controle e validação real por fonte.
- Bases faltantes informadas pelos documentos: ASVs AC; embargos poligonais CE, DF, RO, RR e SP; duas bases de pontos AM; bases históricas e passivas das consolidações. `bases_inventario.csv` compara os nomes configurados com arquivos externos em `received_icv`; conteúdos de ZIPs não foram inventariados nessa verificação, e candidatos não foram escolhidos automaticamente.
- Confirmar os 58 registros retirados de BA, composição federal dos embargos AM, source FEMARH/RR na base IBAMA de RR e recorte de desembargo sem vincular processo.
- Confirmar diferenças Python/ArcGIS, incluindo a diferença IBAMA descrita na nota. Não foram reproduzidas nesta revisão.
- Adaptar o catálogo e o processamento do painel ao novo motor, preservando mapeamentos, datas, consentimento de reparo, progresso, linhagem, publicação e histórico. Essa parte permanece pendente, não foi substituída por uma alegação de atualização concluída.

## Uso da biblioteca integrada

Na pasta do repositório, após instalar as dependências do projeto:

```powershell
python -m icv_geo.fluxos_v026 --listar
python -m icv_geo.fluxos_v026 --config C:/ICV/config.local.toml --fluxo pi_asvs
```

Crie sua configuração a partir de `examples/fluxos_v026/config.example.toml`; ajuste caminhos e datas sem sobrescrever uma configuração já existente. Os caminhos relativos são resolvidos a partir da pasta desse novo TOML. Escolha uma pasta de saída nova. Use `--todos` apenas após conferir todas as entradas e extras históricos. A biblioteca não utiliza nem migra credenciais do painel.

## Pacote e reversão

O ZIP de integração contém novos módulos, testes, exemplo e relatório, além do patch das alterações necessárias em pyproject.toml e MANIFEST.in. O código local já está atualizado; o ZIP serve para revisão/transporte. Em outra cópia do repositório, revise e aplique o patch (não substitua configurações existentes). Não contém bases de usuários, acervo, credenciais nem resultados geográficos com atributos pessoais.

Para reverter esta integração local, remova somente os arquivos adicionados listados no ZIP e reverta somente os hunks identificados em `repositorio.patch`, preservando quaisquer alterações posteriores. Não reverta globalmente o repositório nem apague dados.
