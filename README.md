# ICV — automação de geoprocessamento v0.3.0

Produto 1.2, TDR 076/2026. Aplicação local com validação, preparação técnica, nove fluxos estaduais candidatos a homologação (GO, MT, PI e ASVs MG), relatórios, histórico e gravação explícita em tabela nova no PostGIS.

Consulte o [guia dos fluxos estaduais e pendências](docs/FLUXOS_ESTADUAIS.md) antes de executar. Importar um arquivo não executa suas regras automaticamente: abra a carga, escolha **Processamento ICV por estado**, configure as entradas e confira a prévia.

Esta versão não comprova equivalência com ArcGIS nem conclusão integral do produto contratual. Identificadores, áreas, reparos e saídas precisam de comparação com resultados legados e aceite do ICV. Embargos MG e pontos GO não possuem fluxo implementado com os scripts recebidos.

O pacote Windows inclui o runtime; para código-fonte, veja a instalação abaixo. A senha continua protegida com DPAPI do Windows e restaurada no mesmo usuário/computador; veja [instruções](docs/SENHA_SALVA.md). O acervo SQLite e os arquivos locais são preservados; o PostGIS recebe saídas quando o operador solicita.

## Instalação

Python 3.11 ou superior. Execução local verificada no Windows/Python 3.14; as demais
combinações são alvos da CI, ainda dependentes de execução no GitHub.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Linux/macOS: ativar com `source .venv/bin/activate`. Para uso sem ferramentas de
desenvolvimento: `python -m pip install -r requirements.txt`.
`pyproject.toml` é a fonte das dependências; o arquivo `requirements-tested.txt`
registra as versões do ambiente usado nesta entrega, sem garantir compatibilidade
de todos os sistemas. Para reproduzi-lo: `pip install -r requirements-tested.txt`
e depois `pip install --no-deps .`. Atualizações devem passar pelos testes.

## Demonstração sintética

```powershell
python examples/generate.py
icv-geo validate examples/synthetic/alerts.geojson
icv-geo run examples/synthetic/alerts.geojson examples/synthetic/zones.geojson --analysis-crs EPSG:31981
icv-geo batch examples/batch.json
```

São retângulos fictícios; a interseção esperada é aproximadamente **0,5 ha**.
EPSG:31981 (SIRGAS 2000 / UTM 21S) serve somente para este exemplo local: não é
projeção aprovada para cobertura nacional. A definição de Albers/SIRGAS 2000
registrada no Produto 1.1 precisa dos parâmetros e aprovação do ICV.

Cada execução cria `runs/<identificador>/intersection.gpkg` e `manifest.json`,
com hashes SHA-256, contagens, CRS, método de área e versões. Não sobrescreve
execuções anteriores. Uma pasta com `FAILED` ou sem manifesto concluído não deve
ser publicada. Em lote, interrompe no primeiro erro; jobs anteriores concluídos
permanecem e uma nova execução gera novos identificadores.

O pipeline demonstrativo lê GeoJSON ou GeoPackage com uma camada, valida,
reprojeta explicitamente, intersecta e calcula área plana. `--repair` habilita
reparo explícito. Mudanças de tipo são preservadas; contatos em linha/ponto
fazem o cálculo de área recusar a saída para exigir uma decisão de negócio.
Interseção vazia também não é publicada pelo pipeline demonstrativo.

CRS ausente, geometrias nulas/vazias/inválidas são recusados. A área exige CRS
projetado em metros; isso verifica unidades, **não** adequação cartográfica,
área de uso, distorção ou transformação de datum homologada. Não usar troca de
rótulo de CRS como reprojeção. Validade geométrica não comprova topologia de
camada: sobreposições, lacunas e duplicidades precisam de regras específicas.

## Módulos

| Módulo | Responsabilidade |
|---|---|
| `config` | Variáveis de ambiente, sem segredos no código |
| `validation` | CRS, geometrias e unidades |
| `vector` | Reparo, reprojeção, interseção, spatial join, dissolve, append, normalização e área |
| `database` | Leitura e escrita transacional PostGIS, identificação SQL restrita |
| `pipeline` | Exemplo ponta a ponta, rastreabilidade e saídas isoladas |
| `cli` | Validação, execução individual/lote e acesso ao banco |

Spatial join usa relação um-para-muitos e preserva a geometria da esquerda;
duplicação de linhas por múltiplas correspondências é esperada. Dissolve retém
somente chave e geometria. Append exige esquema/tipos idênticos, sem deduplicar.
Normalização requer mapeamento explícito e falha nas conversões inválidas.
Não há regras de datas, nomes de detentores, precedência, publicação interna/
externa ou conversão de R/ArcPy implementadas nesta base.

## PostGIS e ambiente

Administrador deve criar banco, extensão PostGIS e usuário com acesso mínimo.
Não há instalação automática de servidor ou extensão. Configure a URL por
variável de ambiente ou pelo gerenciador de segredos adotado pelo ICV:

```powershell
$env:ICV_DATABASE_URL = "postgresql+psycopg://usuario:SENHA@localhost:5432/icv"
$env:ICV_LOG_LEVEL = "INFO"
icv-geo db-check
icv-geo db-load runs/IDENTIFICADOR/intersection.gpkg tabela_nova
```

O exemplo contém placeholder, nunca uma senha real. Evite credenciais no histórico
do terminal; injete-as por mecanismo seguro em produção. `.env.example` documenta
variáveis, mas `.env` não é carregado automaticamente. Em conexão remota exigir TLS
com verificação do certificado e identidade do servidor.

Escrita usa transação e falha se a tabela existe; não há replace/append destrutivo.
Leitura espera coluna `geometry`; gravação requer SRID EPSG reconhecido. Para CRS
customizado, registrar SRID e definir contrato antes de ampliar o adaptador.
GeoAlchemy2 cria índice espacial na escrita padrão; verificar planos e índices
no ambiente real. Nenhuma otimização de volume nacional foi demonstrada.

Logs JSON vão para stderr com eventos e classe do erro, sem conteúdo de linhas,
SQL ou credenciais. Saídas úteis vão para stdout. CLI retorna 0 em sucesso, 1 em
falha de execução e 2 em erro de argumentos. Para diagnóstico detalhado use as
funções Python em ambiente restrito; não publique exceções brutas.

## Qualidade

```powershell
ruff check .
pytest -m "not integration" --cov=icv_geo
python -m build
```

O teste de integração exige banco **descartável** com PostGIS e permissão para
criar/remover schemas. Ele usa apenas um schema aleatório `test_<uuid>`:

```powershell
$env:ICV_TEST_DATABASE_URL = "postgresql+psycopg://usuario:SENHA@localhost:5432/icv_test"
pytest -m integration
```

Sem essa variável o teste é ignorado, nunca registrado como integração aprovada.
A CI inclui Windows/Linux, Python 3.11/3.14, PostGIS descartável, build e pip-audit.
Dependabot prepara atualizações de dependências e Actions. Ver `SECURITY.md` para
configurações que precisam ser habilitadas na conta GitHub.

## Preparação do GitHub

Dentro desta pasta, após revisar arquivos e direitos de publicação:

```text
git init -b main
git add .
git commit -m "Implementa base técnica inicial do Produto 1.2"
git remote add origin URL_DO_REPOSITORIO_AUTORIZADO
git push -u origin main
```

Nenhum dado recebido, TDR, relatório privado ou segredo deve entrar no repositório.
Não foi atribuída licença sem decisão do titular; definir licença e autoria antes
de publicação pública. `docs/HOMOLOGACAO.md` detalha o material e os critérios
pendentes. `docs/VALIDACAO.md` registra somente verificações efetivamente executadas.

## Referências técnicas

- TDR 076/2026, páginas 3–4: arquitetura, migração, segurança, CLI e Produto 1.2.
- [GeoPandas overlay](https://geopandas.org/en/stable/docs/reference/api/geopandas.overlay.html)
- [GeoPandas make_valid](https://geopandas.org/en/stable/docs/reference/api/geopandas.GeoSeries.make_valid.html)
- [SQLAlchemy engines](https://docs.sqlalchemy.org/en/20/core/engines.html)
- [PostGIS](https://postgis.net/docs/)

O TDR e os diagnósticos locais foram consultados; não são redistribuídos no pacote.

Na v0.2.1, configure o PostGIS pela tela Configurações. O perfil sem senha fica salvo; a senha permanece somente na memória durante a execução.

Executável portátil Windows disponível na v0.2.2. Consulte [guia do executável](docs/EXECUTAVEL_WINDOWS.md).


### Processamento padrão por fonte

A interface vincula cada fonte e estado a um fluxo obrigatório. ASVs FEAM / MG FEAM
em MG usa `mg_feam` (lógica dos scripts pol_b/pol_c recebidos, que diferem na data-base).
O sistema não executa arquivos Python enviados: aplica a implementação das regras,
ainda sujeita à homologação. Datas e opções de reparo continuam explícitas.

O aplicativo inclui uma biblioteca offline com os limites oficiais IBGE 2024 das
27 unidades da federação. A referência do estado é selecionada automaticamente,
sem importação manual. Uma escolha explícita anterior é preservada e aparece
na configuração do fluxo; é possível voltar à referência da biblioteca nessa tela.

Fontes reconhecidas usam correspondência exata de nomes cadastrados (ignorando caixa,
acentos e espaços repetidos), sem inferência por semelhança ou somente pela UF.
Para outros nomes, configure uma vez o fluxo. O vínculo é salvo no catálogo local,
reutilizado nos próximos meses e preservado ao reiniciar. Bases auxiliares de fluxos
com múltiplas entradas ainda precisam ser selecionadas por execução.

O servidor aplica o padrão tanto na prévia quanto na execução e rejeita fluxo/limite
divergentes. Fontes com fluxo vinculado não podem usar a preparação técnica simples.
Alterações de padrão não mudam resultados históricos; cada execução mantém seus
identificadores de entradas, hashes e fluxo no relatório. A importação não dispara
a execução automaticamente nem publica dados no PostGIS.


### Recebimento de scripts — 09/11/2026 (integração concluída em 10/11/2026)

Comparação dos oito scripts: seis idênticos aos recebidos; MT ASVs filtradas
contém apenas uma linha em branco adicional na expressão SQL, sem mudança de regra.
Novo: `08 - Espirito Santo.py`, incorporado como `es_embargo` (IDAF/ES).

Na importação selecione ES e fonte `Embargos IDAF`. O fluxo seleciona feições
que intersectam o limite ES IBGE 2024, sem recortar as geometrias, e normaliza
PROCESSO, ITEM, SUBITEM, IUF_DATA e DATA_DA_VI. Descrição usa ITEM-SUBITEM;
detentor e CPF/CNPJ ficam em branco conforme o script. Datas seguem dia primeiro
e intervalo 1980–2026. Datas incompletas ficam vazias e entram no contador do
relatório, evitando herdar mês/dia da máquina. IDs usam a linha original como
nos demais fluxos; reparos continuam opcionais e auditados.

Pendente para homologar ES: base completa fiscalizações_rev, procedimento que
produz essa revisão, limite ES IBGE 2024 usado pelo ICV e resultado legado para
comparação. Testes sintéticos não substituem essa comparação. Os scripts
federais idênticos foram mantidos como referência; não foram ativados como
fluxos executáveis nesta atualização e ainda dependem das entradas discutidas.


### Biblioteca de limites IBGE 2024 (10/11/2026)

A tela Biblioteca de limites lista as 27 UFs (incluindo DF), edição, CRS, URL de
origem, SHA-256 e disponibilidade de fluxos, com download do ZIP original.
Os arquivos são distribuídos com o aplicativo e funcionam sem internet.
A importação aceita todas as UFs; fluxos específicos continuam disponíveis apenas
onde implementados. Limite nacional e biomas são camadas distintas, não incluídas.

Os arquivos oficiais estão em `src/icv_geo/dashboard/boundaries`, acompanhados de
manifesto com URL e hash. Na primeira execução que utiliza uma referência, uma cópia
é preservada no acervo com identificador estável. Essa cópia não aparece como carga
mensal nem altera indicadores ou relatórios de bases. O arquivo distribuído é
verificado por hash antes de uso, e as cópias são verificadas pelo processamento.
As referências da biblioteca não podem receber mapeamentos ou alterações pela API.
Os relatórios de execução registram a procedência do limite. Não há atualização
silenciosa de edição nem substituição de configurações explícitas já salvas.

Origem: https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_municipais/municipio_2024/UFs/

Verificado: 27 arquivos completos, geometrias válidas, UF correspondente e
SIRGAS 2000 (EPSG:4674). A correspondência com eventuais cópias modificadas pelo ICV
permanece parte da homologação. Para manutenção, uma edição futura deve ter nova
identificação, manifesto e testes; não substituir os arquivos 2024 por outra edição.


### Envio de resultados ao PostgreSQL (10/11/2026)

Configure a conexão no aplicativo. O fluxo estadual apresenta a opção marcada
Enviar somente o resultado ao PostgreSQL após processar. Desmarque para manter
apenas a versão local. A importação e a prévia nunca enviam as bases originais.

Cada resultado é enviado a uma tabela nova em public, com nome automático
icv_<uf>_<id da versão>. A cópia enviada usa SIRGAS 2000 (EPSG:4674), preservando
as colunas de área calculadas no processamento; o arquivo local mantém seu CRS.
Não calcular hectares diretamente com ST_Area(geometry)/10000 sobre essa geometria
em graus. O envio manual permite nome de tabela e schema específicos.

A tabela de controle icv_publications é gravada na mesma transação que o resultado.
Repetir o envio da mesma versão ao mesmo destino não duplica a tabela. Colisões com
tabelas existentes falham sem substituir dados. O usuário do banco precisa de
permissão para criar tabelas no schema escolhido e PostGIS deve estar instalado.
O aplicativo não instala extensões nem concede permissões automaticamente.

Falhas de conexão ou gravação deixam a versão no acervo com Envio pendente. Em
Versões e resultados, use Enviar este resultado ao PostgreSQL para tentar novamente,
sem reprocessar. O botão usa a conexão atualmente configurada. O registro da carga
mostra destino, tabela, estado e data de envio, sem guardar credenciais em relatórios.
Resultados vazios ou inválidos não são enviados; devem ser revisados no acervo.

O acervo e o histórico SQLite continuam necessários. Isso não migra o catálogo
inteiro para PostgreSQL nem envia originais ou limites da biblioteca ao banco.
A publicação no banco é armazenamento do resultado, não homologação pelo ICV.


### Prévia espacial e imagem para apresentação

Em uma carga com fluxo implementado, confira entradas/datas e autorizações e clique
Conferir prévia do processamento. A janela de mapa exibe a base original, o resultado
previsto, exclusões, resultados cujas entradas tiveram reparo e o limite IBGE.
Ative/desative camadas, arraste, amplie, enquadre os dados ou o limite. Clique em uma
feição ou busque um processo para consultar campos técnicos e motivos de exclusão.
Detentores e CPF/CNPJ não são enviados ao mapa. Áreas e contagens antes/depois
permanecem calculadas pelo fluxo completo; áreas parciais são identificadas.

Baixar imagem PNG gera uma imagem de 1800 × 1280 com o enquadramento atual, camadas
visíveis, legenda, contagens exibidas/totais, métricas e identificação de prévia não
homologada. O mapa funciona offline, sem tiles ou imagens de satélite; a grade é
orientativa e não deve ser usada para medir área/distância. A camada original permite
comparar remoções parciais por desembargo com a saída; a camada de excluídas mostra
feições inteiramente separadas, na posição original quando representável.

Para limitar o volume no navegador, cada camada admite até 1500 feições e um orçamento
de vértices, até 160 mil no conjunto. Pode haver amostragem e simplificação somente
nas cópias visuais. A interface e a imagem informam omissões/simplificações; não se
deve interpretar ausência no mapa como ausência no processamento. Até 300 registros
de exclusão são listados na prévia, com total informado. Os relatórios da execução
mantêm a lista completa. Geometrias ausentes ou não representáveis não ganham
localização inventada. Reparos de uma entrada são rastreados por papel e linha original.

A prévia não cria versão processada, não modifica entradas e nunca publica no PostGIS,
mesmo quando Enviar resultado estiver marcado. A referência IBGE pode ser copiada
para o acervo na primeira utilização para rastreabilidade. Alterar parâmetros invalida
a prévia mostrada; recalcule para comparar. Executar fluxo recalcula o resultado com
os parâmetros atuais. Nenhuma equivalência com ArcGIS é alegada.

### Referência vigente dos campos

As planilhas de controle recebidas em 10/11/2026 confirmam `expira_dat` (ASVs) e `src_cd_pro` (ASVs e embargos). Estes nomes prevalecem sobre `expira_at` e `src_cd_aut` da nota anterior. Ver [decisão, células de referência e pendências](docs/referencia_campos_2026-09.md). A decisão não altera tabelas já publicadas.
