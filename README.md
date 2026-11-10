# ICV — Gestão de bases geoespaciais

Aplicação local para importar, validar e processar bases geoespaciais do ICV, com prévia em mapa, relatórios, histórico mensal e envio dos resultados ao PostgreSQL/PostGIS. Os fluxos disponíveis estão em homologação pelo ICV.

## Instalação e acesso

**Pacote Windows:** extraia a pasta completa e abra `ICV_Gestao_de_Bases.exe`. Mantenha a pasta `_internal` junto ao executável. Não é necessário instalar Python.

**Código-fonte no Windows:** instale Python 3.11 ou superior. Na pasta do projeto, execute `Instalar_dashboard.cmd` uma vez. Depois, use `Abrir_dashboard.cmd` para abrir a aplicação no navegador.

Para enviar resultados ao banco, tenha acesso a um PostgreSQL com PostGIS habilitado e informe a conexão na tela **Configurações**. O banco é instalado separadamente.

Preserve a pasta do acervo: ela guarda os arquivos e o histórico local da aplicação.
