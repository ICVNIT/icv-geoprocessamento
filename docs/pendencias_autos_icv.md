# Atualização de 15/12/2026

AP usa o limite do Amapá e PA usa pa-atif-, conforme confirmação recebida.
PR liberado para testes. Os autos de infração em polígonos mantêm descriptio em branco, sem filtro por descrição. A validação territorial continua ativa.
O consolidado de polígonos exige GO, MG, MT, PB e RR com UF validada.
O caminho duplicado da PB não é usado. Falta receber a camada poligonal preparada de RR para validar a execução real. Os pontos de RR pertencem ao fluxo de pontos.

## Histórico de 08/12/2026

Confirmados: SC usa UF SC; MT fora SIGA mantém DATA_VENCI com conversão d/mm/yyyy para yyyy-mm-dd; RR usa CIPA/RR (FEMARH no nome foi erro de exportação); MS usa MS, sendo go_ temporário erro de cópia. Fluxos liberados para testes, sem presumir homologação.

O arquivo 01 - br_ autos de infracao- filtros - pontos.py foi recebido completo. Seu conteúdo executa consolidação Repair/Merge/Erase/Merge de buffers já preparados (estaduais incluindo SC, ICMBio e IBAMA), não filtro por atributos. Vinculado ao fluxo nacional de consolidação existente; original recebido preservado.

Continuam pendentes: AP (limite AM), PR (descrição vazia e filtro), PA (prefixo sc-atif-) e consolidação poligonal BRA (RR repetindo caminho PB). Esses quatro fluxos permanecem bloqueados.

---
Histórico de 28/11/2026 — superado nos pontos confirmados acima:

# Autos de infração — questões para o ICV

Pacote recebido em 28/11/2026: 25 scripts. Por orientação de Gabriel, os sete casos abaixo permanecem bloqueados para processamento até confirmação. Nenhuma correção proposta foi autorizada.

| Fonte | Confirmação necessária |
| --- | --- |
| AP — pontos | O script usa o limite do Amazonas. Devemos usar o limite do Amapá? |
| SC — pontos | O script grava UF PB. Devemos gravar SC? |
| MT — pontos fora do SIGA | `infrac_dat` usa `DATA_VENCI`. Essa é a data correta da infração? Se não, qual campo usar? |
| PR — polígonos | O script deixa `descriptio` vazio e depois filtra por descrição, eliminando todos os registros. Deve haver um campo de descrição ou a base deve ficar sem esse filtro? |
| PA — pontos | `source_cod` começa com `sc-atif-`. Manter identificadores do legado ou corrigir para `pa-atif-`? |
| RR — pontos | O arquivo se chama FEMARH, mas grava `source = CIPA/RR`. Qual órgão deve constar? |
| BRA — consolidação de polígonos | A entrada RR aponta para o mesmo arquivo de PB. Qual é a entrada correta de RR? |

Além desses casos, `01 - br_ autos de infracao- filtros - pontos.py` continua com apenas cabeçalho. Solicitar a versão completa; não há regra a executar nele.

As demais traduções ficam disponíveis para testes, não homologadas. Requerem as bases preparadas/revisadas citadas nos scripts; este ZIP não contém bases. CE possui duas versões distintas, com duas ou três entradas, que não devem ser misturadas. Consolidação nacional de buffers exige autos estaduais e federais já preparados, não pontos brutos. Importe a entrada principal nacional como BRA; as auxiliares podem vir dos estados.

Os pontos recebem buffer de 60 m em Albers/SIRGAS 2000; saídas em EPSG:4674, textos UTF-8 e campos próprios `infrac_dat`/`aif_area`. Datas de ação futuras à obtenção recebem NULL. IDs usam a posição da entrada, não FID/OBJECTID temporários. O buffer mantém atributos do ponto de origem; é necessário comparar com o SpatialJoin do legado em pontos próximos. Reparos, filtros, áreas e atributos precisam de comparação com saídas do ICV nas mesmas bases.
