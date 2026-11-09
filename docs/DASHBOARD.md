# Atualização v0.2.3

A conexão agora persiste com senha criptografada pelo Windows. Consulte [senha salva](SENHA_SALVA.md). As instruções abaixo sobre senha apenas em memória descrevem versões anteriores e são substituídas por esta atualização.

# Dashboard local — v0.2.1

Aplicação Python com interface no navegador, executada somente neste computador.
O catálogo e o histórico ficam em SQLite; a gravação das camadas no PostgreSQL/PostGIS é opcional e explícita. Não exige PostGIS para consultar ou validar o acervo.

## Instalar e abrir no Windows

1. Extraia o pacote **dashboard local com dados** em uma pasta nova, por exemplo `C:\Projetos\icv-dashboard`. Não substitua sua instalação anterior.
2. Com Python 3.11 ou superior instalado, abra `Instalar_dashboard.cmd`. A primeira instalação exige internet para baixar dependências.
3. Abra `Abrir_dashboard.cmd`. Mantenha a janela aberta e acesse http://127.0.0.1:8765.
4. Para encerrar, pressione Ctrl+C na janela do servidor. Os arquivos e o histórico permanecem salvos.

Se preferir PowerShell, execute cada linha separadamente, dentro da pasta extraída:

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dashboard,dev]"
```

```powershell
.\.venv\Scripts\python.exe -m icv_geo.dashboard.app
```

## O que já funciona

- Catálogo real GO, MT e PI, filtros por fonte, estado e competência.
- Importação de uma camada por arquivo: ZIP de shapefile, GeoPackage, KML ou GeoJSON.
- Validação de leitura, CRS, limites geográficos, geometrias e possíveis problemas de acentuação.
- Contagens e área antes/depois; download de relatório CSV consolidado e JSON detalhado.
- Mapeamento explícito de nomes de campos e comparação com esquema de referência adotado pelo operador.
- Preparação de uma cópia GeoPackage, reparo geométrico opcional, versões e trilha de ações.
- Gravação explícita da última versão técnica em **tabela nova** no PostGIS.
- Gráficos mensais construídos com as competências informadas nos detalhes das cargas.

As 16 entradas iniciais são 5 de GO, 5 de MT, 3 originais de PI e 3 intermediárias revisadas de PI. Estas últimas não duplicam os totais de entrada. A camada de pontos de GO aparece como registros, com zero feições poligonais. Sua incorporação no fluxo de negócio permanece pendente.

Não atribuímos meses com base na data de recebimento. Informe a competência de cada fonte antes de interpretar evolução mensal. Para comparar a mesma fonte, mantenha seu nome ao importar novas cargas. Os gráficos usam a última carga original de cada fonte em cada mês; mudanças na composição das fontes não significam crescimento ou redução territorial.

## Primeiro teste

1. Filtre MT e abra ASVs SEMA.
2. Confira CRS, contagens, campos e área. O pacote inclui uma versão técnica de teste com 5.316 feições preservadas, sem reparos.
3. Em outras bases, revise as advertências antes de preparar. Correções não são aplicadas por semelhança de nomes.
4. Para gerar outra versão, marque a ciência de saída técnica e clique em Preparar cópia e gerar relatório. O arquivo original não é substituído.
5. Use Exportar relatório para baixar o resumo do filtro atual.

A regravação em GeoPackage faz parte de toda preparação; não é apresentada como correção comprovada de qualquer falha da fonte. Reparo geométrico é uma ação separada e opcional.

## Configurar pela interface (v0.2.1)

Abra Configurações e preencha servidor, porta, banco, usuário, senha e SSL. Use Testar dados preenchidos para verificar sem alterar o destino; use Testar e aplicar conexão para verificar e ativar. Falhas preservam a conexão anterior. Nenhuma tabela é criada por esses botões.

Os campos sem senha são salvos localmente em data/dashboard/connection.json. A senha fica somente na memória e o campo é limpo após aplicar. Ao reiniciar, preencha a senha e aplique novamente. Não é necessário configurar variáveis de ambiente. A conexão ICV_DATABASE_URL, se presente ao iniciar, continua sendo suportada.

## Alternativa: conectar por variável de ambiente

Defina as variáveis **na mesma janela PowerShell em que iniciará a aplicação**. A conexão de outra janela não é herdada por um servidor que já está aberto. Encerre a aplicação antes de reiniciá-la com a configuração.

```powershell
$credencialIcv = Get-Credential -UserName "icv_app" -Message "Informe a senha do usuário icv_app"
```

```powershell
$senhaIcvUrl = [System.Uri]::EscapeDataString($credencialIcv.GetNetworkCredential().Password)
```

```powershell
$env:ICV_DATABASE_URL = "postgresql+psycopg://icv_app:${senhaIcvUrl}@localhost:5432/icv_test"
```

```powershell
Remove-Variable credencialIcv, senhaIcvUrl
```

```powershell
.\.venv\Scripts\python.exe -m icv_geo.dashboard.app
```

Abra Configurações e teste a conexão. Nos detalhes de uma versão preparada, informe um nome novo de tabela e confirme a gravação. Isso ainda não executa atualização incremental, substituição de tabelas oficiais ou regras de publicação do ICV.

## Critérios e limites

- Área calculada em hectares, com projeção Albers e elipsoide GRS80 proposta no diagnóstico; exige homologação. O CRS da camada de saída é preservado.
- Área é a soma das feições, não a união sem sobreposição. Camadas diferentes também podem se sobrepor.
- Geometrias inválidas, ausentes ou coordenadas fora dos limites declarados não entram silenciosamente na área. O painel sinaliza soma parcial/indisponível; não use como total territorial oficial.
- Uma MultiPolygon conta como uma feição, não como a soma de suas partes.
- Problemas de acentuação são indícios, não diagnóstico definitivo. A opção de codificação deve ser validada pelo operador.
- O leitor GDAL pode ajustar orientação de anéis em memória; o relatório registra o aviso e o arquivo original é preservado.
- Esta versão não executa os ModelBuilders, scripts R ou regras completas dos estados. Preparação técnica não é resultado homologado nem equivalência com ArcGIS.
- O acervo não inclui meses históricos confirmados. O gráfico não inventa observações.
- O catálogo é de uso local por um operador; não há login, administração multiusuário ou publicação na internet.
- O pacote com dados e os GeoPackages são internos e podem conter atributos pessoais. Não publique no GitHub. O ZIP de código é separado.

## Pendências para homologação

Migrar e testar as regras completas de GO/PI/MT com os scripts e modelos disponíveis; completar entradas auxiliares ausentes; validar escopo dos pontos de GO; confirmar CRS/método de área, filtros e critérios de qualidade; comparar resultados com saídas legadas de referência; definir atualização/transação das tabelas oficiais e perfis de acesso; testar gravação no PostGIS do operador; confirmar competências mensais. Operações de reprojeção ou correção de CRS declarado incorretamente não são automáticas nesta interface.

## Backup e código

Com o servidor parado, copie toda a pasta `data/dashboard` (catálogo, entradas e versões). Apenas o banco SQLite não contém as camadas. O caminho pode ser alterado por `ICV_DASHBOARD_DATA` ou `--data-dir`.

O ZIP de código não contém o acervo. Para carregar cópias autorizadas, use a interface ou `scripts/import_acervo.py --help`. Nunca versione arquivos de dados, senhas ou ambientes virtuais.

Testes: `python -m pytest`. O teste de integração exige `ICV_TEST_DATABASE_URL` apontando para banco descartável. Não aponte testes para produção.
