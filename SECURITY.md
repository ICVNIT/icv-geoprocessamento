# Política de segurança

## Como comunicar uma falha

Use a opção **Report a vulnerability** na aba **Security** do GitHub, se disponível.
Se a opção não aparecer, procure a equipe responsável pelo projeto no ICV
por um canal privado já conhecido. Não publique o relato em uma issue aberta.

Informe a versão da aplicação, o impacto observado e os passos para reproduzir
o problema com dados fictícios. Oculte nomes, documentos, caminhos internos,
credenciais e endereços de servidores em capturas de tela e registros.

## Uso local

- Mantenha o painel restrito a este computador (127.0.0.1). Não o exponha na rede.
- Use uma conta PostgreSQL com as permissões necessárias para as operações previstas.
  Evite contas de superusuário.
- Restrinja o acesso ao acervo, às configurações e aos backups. A proteção da senha
  pelo Windows não impede o acesso por programas executados na mesma conta.
- Mantenha cópias de segurança do acervo e do banco e teste a restauração.

## Publicação de código e versões

- Distribua apenas o executável e as dependências geradas pela compilação limpa.
  Não inclua acervos, bases de trabalho, relatórios reais, arquivos de conexão ou logs.
- Revise os textos da biblioteca e os parâmetros do inventário antes de publicar.
  Preserve os originais em local restrito. Os textos para consulta não devem ser executados.
- Confira os alertas do Dependabot e os resultados do pip-audit na integração contínua.
  Revise as alterações antes de publicar uma atualização.

## Em caso de exposição

Comunique imediatamente o responsável do ICV por canal privado. Se houver uma
credencial exposta, solicite sua revogação e substituição imediatas. Registre
as versões e os locais afetados sem reproduzir o conteúdo sensível.

Avalie com os responsáveis a restrição de acesso e a remoção do conteúdo de
arquivos, histórico, pacotes, registros de execução e cópias já distribuídas.
Uma nova versão não remove as anteriores. Coordene qualquer reescrita do
histórico com os mantenedores e colaboradores.
