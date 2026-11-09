# Verificação da versão inicial

Data local: 04/11/2026, America/Sao_Paulo. Python 3.14.2, Windows x64.

| Verificação executada | Resultado |
|---|---|
| pytest, suíte completa | 27 aprovados; 1 ignorado (PostGIS) |
| Cobertura de linhas | 83% do pacote; não mede equivalência funcional com o legado |
| Ruff | Sem erros |
| pip check | Sem incompatibilidades declaradas |
| Build | Wheel e distribuição de fontes gerados |
| Exemplo sintético via CLI batch | GeoPackage e manifesto concluídos |
| pip-audit nas dependências runtime fixadas | Nenhuma vulnerabilidade conhecida retornada na consulta |

Evidências: `evidence/tests.xml`, `evidence/audit.json`, `requirements-tested.txt`.
A auditoria consulta versões publicadas; não certifica ausência de vulnerabilidades,
não é varredura de segredos e não analisa o código do projeto ou bibliotecas nativas
embutidas nas distribuições. As dependências transitivas do ambiente Windows foram
incluídas. A CI também audita as versões resolvidas no ambiente de execução.

O teste PostGIS foi ignorado por ausência de `ICV_TEST_DATABASE_URL`; nenhum servidor
real foi testado. O workflow foi escrito, mas não executado no GitHub. Os resultados
Windows não comprovam execução Linux, Python 3.11, performance nacional, equivalência
ArcGIS, aprovação de segurança ou homologação pelo ICV.

O primeiro teste local teve erro de acesso à pasta temporária do ambiente de
execução. A suíte final passou com pasta temporária isolada no workspace; não foi
necessário alterar as expectativas dos testes. O build usou TEMP/TMP apontando
para diretório gravável pelo mesmo motivo.

Critérios cobertos: áreas conhecidas, interseção e atributos, contatos em linha,
reparo explícito, CRS incompatíveis/ausentes, geometrias inválidas/nulas/vazias,
unidades de área, reprojeção, dissolve, append, normalização, GeoPackage, manifesto,
lote, falhas de entrada, proteção de credenciais e identificadores SQL.
