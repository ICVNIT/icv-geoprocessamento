# Referência vigente para os nomes dos campos

Decisão do usuário em 10/11/2026: as três planilhas recebidas abaixo têm prioridade sobre a nota metodológica e os scripts antigos nos pontos que documentam. Esta revisão resolve a divergência de nomes; não declara implementadas todas as regras e fontes listadas nas planilhas.

## Nomes confirmados

| Tema | Campo de saída | Referência |
| --- | --- | --- |
| ASVs | `expira_dat` | Controle ASVs, aba `Tabela de atributos`, E12 e E29 |
| ASVs | `src_cd_pro` | Controle ASVs, aba `Tabela de atributos`, E9 e E26 |
| Embargos | `src_cd_pro` | Controle Embargos, aba `Tabela Atributos`, E9 e E25 |

A coluna E (`Campo modelo`) está marcada como `Decisão Final`. `src_cd_pro` significa número do processo; `expira_dat`, data de vencimento da autorização. Ambos são TEXT de até 100 caracteres segundo as tabelas.

Não renomear esses campos para `expira_at` ou `src_cd_aut` com base na nota anterior. A aplicação já gera os nomes confirmados e a publicação no PostgreSQL preserva as colunas. Não há migração de nomes nem alteração de tabelas existentes nesta revisão.

## Critério para próximas implementações

Usar as tabelas de atributos como referência de esquema e as abas de padronização como referência por fonte. Os cabeçalhos operacionais `date_d_base` e `jurisdic` diferem dos nomes finais `dat_d_base` e `jurisdicti`; não tratá-los como renomeação automática da saída.

A planilha de fontes do monitor é um inventário de acesso e arquivos, não um dicionário dos campos finais. Datas de coleta históricas e contagens das planilhas não devem ser fixadas como valores das próximas cargas.

Permanecem pendentes a revisão integral dos mapeamentos/filtros por fonte e a conformidade completa de tipos e comprimentos no banco. Por exemplo, os avisos atuais de comprimento em workflows.py ainda usam 100 para cpf_cnpj_d e 80 para uf/jurisdicti; as tabelas atuais especificam 150 e 50, respectivamente. Isso não é uma migração já realizada. Nenhuma regra de datas foi alterada por esta decisão de nomenclatura.

## Documentos recebidos

- `01 - Controle - Embargos_Transp.Ativa_Setembro_2026.xlsx` — SHA-256 `17c4e9acf21e966b2c1820c51f7a76824afbae5df6c50fccfa58730d4e22e5ee`
- `02 - Controle - ASVs_Transp.Ativa_Setembro_2026.xlsx` — SHA-256 `536e072b054757dfc5db600cecfceb62236f7333d38ea6b3a1e02358df04f05e`
- `fontes_dados_monitor_agosto_2026.xlsx` — SHA-256 `2a7326d4d3236ca370aece5e62e817c7975271d4a408765e97691d5bb4dc2500`
