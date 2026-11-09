# Executável Windows v0.2.4

## Usar com as bases que você já tem

1. Encerre a aplicação antiga (Ctrl+C na janela do servidor).
2. Extraia TODO o ZIP ICV_dashboard_windows_v0.2.4 em uma pasta própria, por exemplo C:\Projetos\ICV-App. Não execute de dentro do ZIP.
3. Abra ICV_Gestao_de_Bases.exe com dois cliques. Python e bibliotecas estão incluídos; não precisa executar Instalar_dashboard.cmd.
4. Na primeira abertura, clique em Selecionar acervo existente e escolha a pasta data\dashboard da instalação anterior. Ela contém catalog.sqlite, inputs e prepared.
5. Clique em Iniciar aplicação. O dashboard abre no navegador e os dados continuam no mesmo local. A seleção fica salva em acervo.json ao lado do executável.
6. Nas próximas aberturas, o executável inicia esse acervo e abre o navegador automaticamente.
7. Para encerrar, use Encerrar na pequena janela do ICV. O fechamento aguarda as operações em andamento. Fechar só a aba não encerra o servidor.

Para criar um acervo vazio, mantenha a pasta sugerida e clique em Iniciar aplicação. Isso não importa automaticamente as bases anteriores. Não execute o servidor antigo e o executável ao mesmo tempo sobre o mesmo acervo.

## Arquivos e banco

Mantenha a pasta _internal ao lado do EXE: ela contém o Python e as bibliotecas. Não copie apenas o EXE. O pacote é portátil, sem instalador, e não exige instalação global do Python. Pode criar um atalho do EXE pela opção Enviar para > Área de trabalho do Windows.

O PostgreSQL/PostGIS continua sendo um serviço separado: use o que já instalou e configure a conexão na interface. A senha pode ser salva criptografada pelo Windows e a conexão é restaurada automaticamente ao reabrir. Informe e salve uma vez na v0.2.4; consulte SENHA_SALVA.md. O executável não instala o PostgreSQL nem migra automaticamente as bases para ele.

A porta é escolhida automaticamente para evitar conflito com outros programas; use Abrir dashboard na janela do ICV, não um endereço fixo salvo.

O ZIP do programa não repete as bases. Antes de atualizar, encerre a aplicação e faça backup de toda a pasta do acervo. Extraia novas versões do programa em outra pasta e selecione o mesmo acervo. Não apague a pasta antiga que contém seus dados.

## Verificação e limites

Build gerado para Windows x64 com PyInstaller 6.22.3 e Python 3.14.2. Testes do pacote incluem Tk, leitura/gravação GeoPackage, transformação de CRS e cálculo de área, páginas/recursos Flask, driver psycopg e ciclo HTTP do servidor. Isso não equivale a teste em máquina limpa sem Python, assinatura digital ou homologação dos fluxos ICV. Executável de desenvolvimento, ainda sem assinatura digital.

Referência de empacotamento: https://pyinstaller.org/en/stable/operating-mode.html

## Reproduzir o build

No ambiente de desenvolvimento com as dependências do projeto instaladas, instale pyinstaller==6.22.3 e execute a partir da raiz do projeto:

    python -m PyInstaller --noconfirm --distpath dist/windows --workpath build/windows scripts/ICV_Gestao_de_Bases.spec

Inclua toda a pasta gerada na distribuição. Não distribua acervo.json, data, credenciais ou caminhos particulares de teste.

## Trocar de acervo — correção v0.2.4

O botão Trocar acervo permanece disponível mesmo após iniciar automaticamente. Escolha outra pasta que contenha catalog.sqlite. A aplicação aguarda operações em andamento, encerra o servidor anterior, libera o acervo e abre o dashboard da nova pasta. Cancelar ou selecionar uma pasta inválida mantém o acervo atual. A aba antiga pode ser fechada; a nova aba usa o novo endereço local. Nenhum arquivo é movido ou apagado. Cada acervo usa sua própria configuração de banco e senha salva.

Para atualizar, encerre a versão anterior, extraia o novo ZIP em outra pasta e selecione o acervo existente. Não apague a pasta que contém suas bases.
