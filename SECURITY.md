# Segurança

Esta base ainda não passou por homologação de segurança do ICV. Antes de produção,
definir responsável, canal privado de reporte, prazo de resposta e política de
retenção. Não inventamos endereço de contato institucional.

## Reportar vulnerabilidade

Não abrir issue pública com credenciais, dados pessoais, caminhos internos ou
amostras reais. Usar o canal privado acordado com os responsáveis pelo repositório;
habilitar Private Vulnerability Reporting quando disponível. Enviar versão,
impacto e reprodução mínima com dados sintéticos. Sem canal definido, procurar
o responsável do projeto por um meio privado já conhecido.

## Controles desta base

- URLs somente no ambiente; nunca no manifesto ou nos logs da CLI.
- Sem eval, execução de scripts recebidos, prompts ou SQL arbitrário na CLI.
- Identificadores SQL restritos; transação e recusa de tabela existente.
- Dados reais, ambientes, segredos e outputs ignorados no Git.
- Dependabot e auditoria de dependências na CI, com permissões de leitura.
- Não executar código legado recebido antes de revisão e isolamento.

## Configurar no GitHub antes de operar

Confirmar recursos disponíveis no plano/visibilidade: dependency graph, alertas
e atualizações de segurança Dependabot, secret scanning/push protection,
proteção de branch, revisão obrigatória e checks obrigatórios. Fixar Actions por
SHA revisado conforme política do ICV. Estes controles de conta não são ativados
somente pela presença dos arquivos deste repositório. Não usar pull_request_target
para executar código de contribuições não confiáveis com segredos.

## Se houver vazamento

Revogar/rotacionar primeiro, restringir acesso e acionar o responsável. Remover
segredos dos arquivos e histórico com procedimento coordenado, incluindo forks,
artefatos e caches. Não basta apagar o último commit. Reescrita de histórico deve
ser autorizada e coordenada com todos os colaboradores. Registrar incidente sem
republicar o segredo. Revisar logs e acessos afetados.

## Operação

Usuário PostGIS sem superusuário, schemas separados, ACLs de diretórios,
criptografia e retenção aprovadas. Limitar tamanho/complexidade das entradas no
ambiente operacional: arquivos geoespaciais não confiáveis podem esgotar memória.
Backup criptografado com `pg_dump` e restauração ensaiada em banco separado;
registrar frequência, retenção, responsável, RPO/RTO e evidência de recuperação.
Não há rotina de backup instalada nem ensaio de restauração nesta entrega.


## Interface local v0.2

O servidor escuta somente em 127.0.0.1. Não exponha na rede: não há autenticação multiusuário. O catálogo SQLite e as camadas em data/dashboard são internos; mantenha backup com o servidor parado. Uploads têm limites de tamanho e extração, e não executam scripts recebidos. A saída GeoPackage conserva atributos internos. POSTs exigem token local e origem compatível. Não inclua credenciais nos relatórios nem publique o pacote com dados.


## Credenciais persistidas — v0.2.3

Senha criptografada com DPAPI CurrentUser. Chaves gerenciadas pelo Windows, sem chave fixa embutida. Perfil e segredo protegidos e vinculados por validação; falha na recuperação desativa conexão e pede nova senha. API não retorna senha/ciphertext. Excluir connection.json, desktop.lock e acervo.json de distribuições de código e do Git. Proteção em repouso não protege contra execução maliciosa sob a mesma conta Windows.
