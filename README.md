# ICV — Gestão de bases geoespaciais

Aplicação local para importar, validar e processar bases geoespaciais do ICV, com prévia em mapa, relatórios, histórico mensal e envio dos resultados ao PostgreSQL/PostGIS. Os fluxos disponíveis estão em homologação pelo ICV.

## Instalação e acesso

**Pacote Windows:** extraia a pasta completa e abra `ICV_Gestao_de_Bases.exe`. Mantenha a pasta `_internal` junto ao executável. Não é necessário instalar Python.

A partir da v0.3.30, abra sempre o executável da pasta principal. Ele consulta as [versões publicadas](https://github.com/ICVNIT/icv-geoprocessamento/releases/latest) ao iniciar. Se houver uma versão mais recente, aguarde a confirmação em Configurações e reabra o programa. A pasta de versões `.icv-versoes` fica ao lado do executável.

**Código-fonte no Windows:** instale Python 3.11 ou superior. Na pasta do projeto, execute `Instalar_dashboard.cmd` uma vez. Depois, use `Abrir_dashboard.cmd` para abrir a aplicação no navegador.

Para enviar resultados ao banco, tenha acesso a um PostgreSQL com PostGIS habilitado e informe a conexão na tela **Configurações**. O banco é instalado separadamente.

Preserve a pasta do acervo: ela guarda os arquivos e o histórico local da aplicação.

## Biblioteca de fluxos 0.3.1

Os 52 fluxos de ASVs/embargos estão disponíveis em **Bases e cargas → Processamento padrão da base** (51 na rotina mensal; AM passiva fora dela). As quatro consolidações nacionais e quatro integrações históricas ficam nos fluxos **BRA**, usando resultados preparados. Aceita também Excel/CSV com coordenadas e vários arquivos da mesma fonte. Homologação por fonte pendente.

A biblioteca pode ser executada por `python -m icv_geo.fluxos_v026`; o nome interno do módulo foi preservado por compatibilidade.

Autos de infração: 20 fluxos/etapas disponíveis para testes e quatro bloqueados até confirmação do ICV. Consulte `docs/pendencias_autos_icv.md`.

Novos envios ao PostgreSQL usam tabelas fixas por tema, com histórico por competência e consultas atuais por UF (por exemplo, `icv.mt_asvs_atual`). Informe o mês da carga. O nome sugerido é usado quando o campo fica vazio. Tabelas de versões anteriores são preservadas e não são migradas automaticamente.
