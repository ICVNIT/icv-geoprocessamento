# v0.2.3 — conexão restaurada automaticamente

Extraia o novo executável em uma pasta própria. Encerre a versão anterior antes de selecionar o mesmo acervo data/dashboard. Em Configurações, informe sua senha uma última vez e clique em Testar e salvar conexão. Ao encerrar e abrir novamente pelo mesmo usuário Windows, a configuração já estará ativa para as próximas gravações. Não é necessário testar/aplicar a cada abertura. A conexão efetiva ao PostGIS ocorre quando utilizada; o banco precisa estar disponível.

Servidor, porta, banco, usuário e SSL ficam no perfil. A senha é criptografada com DPAPI CurrentUser, sem chave embutida no programa, em connection.json junto ao perfil. Não há gravação da senha em texto puro nem retorno da senha pela API. O campo vazio significa manter a senha da conexão atual; ao alterar o destino é necessário informar a senha novamente. O botão Esquecer senha salva remove a credencial persistida e desativa a conexão em memória, preservando os campos do servidor.

A proteção é vinculada ao usuário Windows, normalmente no mesmo computador. Transferir o acervo para outro usuário/máquina pode exigir informar a senha novamente. Ela não protege contra programas que já executam com acesso à mesma conta Windows. Não publique connection.json, ainda que a senha esteja criptografada.

Se o arquivo estiver danificado ou a credencial não puder ser recuperada, o programa pede nova configuração, sem usar silenciosamente outro destino. Uma falha no teste/salvamento preserva a conexão anterior. Perfis antigos sem senha continuam legíveis, mas exigem esse primeiro salvamento.

Referência Microsoft: https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata
