# Fluxos estaduais — versão 0.3.0

Esta versão executa nove fluxos candidatos a homologação, transcritos dos scripts recebidos. Não executa arquivos Python/R enviados pelo operador, não depende de ArcGIS e não alega equivalência geométrica ou de identificadores com ele.

## Como usar na aplicação

1. Encerre a aplicação pelo lançador antes de atualizar. Copie os arquivos do pacote de atualização sobre a instalação Windows v0.2.4, mesclando `_internal`. Preserve `data` e as configurações existentes.
2. Em **Nova atualização**, importe o ZIP do limite estadual como **Referência — limite estadual**, selecionando a UF correta. O pacote inclui downloads oficiais do IBGE 2024, com URL e SHA-256 em `proveniencia.json`. A correspondência com o limite usado pelo ICV deve ser confirmada.
3. Use as bases já importadas. Não é necessário importá-las novamente para usar os novos fluxos. Para entradas faltantes, importe uma camada por carga.
4. Em **Bases e cargas**, abra a entrada principal indicada na tabela abaixo. Localize **Processamento ICV por estado**, escolha o fluxo e selecione as outras entradas.
5. Informe a data-base de cada fonte. Ela não é inferida pelo mês do computador nem pela data da importação. A competência mensal continua sendo informada separadamente nos detalhes da carga.
6. Revise campos e codificação. O mapeamento salvo em cada carga é respeitado; campos ausentes ou tipos incompatíveis com uma referência aprovada bloqueiam o processamento.
7. Escolha conscientemente as opções: reparo, extração de partes poligonais e separação de registros problemáticos. Todos começam desmarcados. Originais são preservados.
8. Use **Conferir prévia do processamento**. Ela calcula o resultado, mas não grava uma versão. Verifique contagens, exclusões e datas convertidas para vazio.
9. Confirme as adaptações e clique em **Executar fluxo e salvar resultado**. A saída aparece em **Versões e resultados** e **Relatórios**.
10. Confira os arquivos de resultado e auditoria. A gravação da última versão no PostGIS continua sendo uma ação explícita, em tabela nova. Não atualiza automaticamente tabelas do ICV.

## Entradas e operações

Todos os fluxos precisam do limite estadual da UF, com CRS conhecido e geometria válida.

| Fluxo | Entrada principal | Outras entradas | Operações |
|---|---|---|---|
| GO/IPÊ | `vw_asv_ipe_sga_publico` | limite GO | Seleção por interseção; normalização de códigos, datas e descrição |
| GO/SGA | `vw_sga_poligono_publico` | limite GO | Mantém Desmatamento e Renovação de licença para desmatamento; entrega também não utilizadas |
| GO/embargos | `vw_embargo_ina_sga_poligono_publico` | `vw_desembargos_ina_sga_poligono_publico`, limite GO | Subtração espacial dos desembargos; seleção por interseção; padronização |
| MT/ASVs | `AUTORIZACAO_DESMATE_SEMA` | limite MT | Remove descrições contendo `geral` ou `isolad`, sem distinguir maiúsculas; preserva não utilizadas |
| MT/embargos | `AREAS_EMBARGADAS_SEMA` | `AREAS_DESEMBARGADAS_SEMA`, `AREA_EMBARGADA_SIGA_POLIGONO`, `AREAS_DESEMBARGADAS_SIGA_POLIGONO`, limite MT | Subtração por sistema, padronização e união das linhas SEMA/SIGA |
| PI/ASVs | `asv_processo_siga.kml` ou revisada | `asv_antes_processo_siga.kml` ou revisada, limite PI | Extração HTML prevista no R quando KML; datas; normalização e união das duas fontes |
| PI/embargos | `Embargos.kml` ou revisada | limite PI | Extração HTML prevista no R quando KML; datas; normalização |
| MG/IEF | `ide_2105_mg_area_autorizada_intervencao_ambiental_ief_pol` | limite MG | Normalização; data de publicação |
| MG/FEAM | `ide_2105_mg_area_autoriz_interv_amb_feam_pol` | limite MG | Normalização; ano da emissão extraído do processo, conforme scripts b/c |

Seleção por interseção preserva a geometria inteira que toca o limite; não faz um recorte. Subtração de desembargos altera a geometria. A união de fontes adiciona linhas e não dissolve sobreposições.

O nome original da base GO/IPÊ é mantido. Não existe obrigação de arquivo com sufixo `_rev` para Goiás.

## Arquivos de cada execução

- `resultado.gpkg`: somente campos padronizados e geometria, na projeção métrica escolhida.
- `nao_utilizadas.gpkg`: quando há registros excluídos pelo filtro de descrição.
- `linhagem.csv`: papel da fonte, ID da carga, posição original da feição e posição da saída. Posições começam em zero.
- `exclusoes.csv`: identifica registros fora do estado, totalmente desembargados, não utilizados pelo filtro ou separados por problema geométrico. Registros parcialmente desembargados permanecem na saída.
- `relatorio.json`: parâmetros, versões das regras, hashes dos scripts e entradas, codificação, mapeamentos, datas-base, contagens, áreas, operações, opções e adaptações.

Os arquivos brutos permanecem no acervo, inclusive quando uma feição não entra no resultado. Relatórios não incluem nomes/CPF dos titulares; esses atributos continuam nas bases e saídas locais quando previstos nos scripts.

## Adaptações que precisam de homologação

1. **Identificadores:** `source_cod` usa a posição original zero-based da feição e o processo no padrão de prefixo do script. Isso é determinístico para o mesmo arquivo, mas não reproduz OBJECTID/FID temporários recriados pelo ArcGIS nem garante estabilidade se a fonte reordenar registros. Não usar como chave de atualização de produção antes de definir a política de IDs. Colisões de `source_cod` bloqueiam a consolidação.
2. **CRS e área:** os scripts com `shape.area / 10000` não esclarecem por si só a projeção do ambiente legado. O programa exige projeção em metros, editável pelo operador, e propõe Albers/GRS80. Os relatórios usam o método Albers comparável nas entradas originais e na saída, identificando totais parciais. Soma de áreas pode incluir sobreposições; não representa união territorial.
3. **Reparo:** GEOS pode diferir de ArcGIS e do `sf`/S2 usado em R. Há validação e, se autorizado, reparo antes e depois da reprojeção e após subtração. O contador informa operações de reparo, podendo incluir mais de uma na mesma feição. Coleções só têm partes poligonais extraídas com autorização. Falhas, vazios ou coordenadas impossíveis bloqueiam, salvo separação explicitamente autorizada.
4. **Piauí:** a preparação R produz `Detentor_d`, enquanto o script ArcPy pede `deten`. A ligação explícita entre esses campos foi implementada e registrada. Variações apenas de maiúsculas/minúsculas são aceitas, como no acesso a campos do ArcGIS; nomes parecidos não são associados.
5. **Datas:** foram mantidos os cortes de ano dos scripts, inclusive rejeição de anos a partir de 2027 em certas fontes. Confirmar se essa regra deve ser parametrizada para os próximos ciclos. Datas não reconhecidas ficam vazias e são contadas; não são inventadas. O parser de HTML também reconhece atributos nas tags e entidades HTML, diferença operacional documentada em relação ao R de embargos.
6. **MT/ASVs:** a seleção seguida de exclusão foi interpretada como remoção de descrições contendo `geral`/`isolad`. Confirmar a intenção e a saída de referência do ModelBuilder. A cópia de não utilizadas serve à auditoria dessa interpretação.
7. **MG/FEAM:** os scripts b/c declaram `source=IEF/MG`; esse valor foi preservado, sem substituí-lo por FEAM por suposição. Eles diferem na data-base, agora informada pelo operador.
8. **Limites:** os downloads oficiais de 2024 não comprovam identidade com as camadas renomeadas no projeto ArcGIS do ICV. Comparar essas geometrias ou seus hashes antes da homologação.
9. **Campos:** valores que excedem os comprimentos declarados no legado são preservados no GeoPackage e contados no relatório, salvo o truncamento explícito de descrição do GO/IPÊ. Confirmar limites e tratamento de nulos no banco final.
10. **Texto:** alertas de acentuação exigem revisão da codificação. É possível aceitar explicitamente preservar o texto com alerta para teste; o sistema não o corrige. Essa escolha fica registrada e pode afetar classificações textuais.

## Material ainda necessário

- Resultados produzidos pelo fluxo legado para as mesmas entradas, datas-base e limites, para comparar feições, atributos, exclusões, geometrias e áreas com tolerâncias acordadas.
- ModelBuilders `.atbx/.tbx` ou documentação dos ambientes e parâmetros não contidos nos scripts exportados, sobretudo CRS, tolerâncias e IDs temporários.
- Definição do tratamento dos embargos em pontos de GO: o script poligonal recebido não os inclui.
- Script/fluxo de embargos MG, caso faça parte da entrega. Recebemos a base, mas os três scripts MG tratam ASVs.
- Política final de atualização do PostGIS (chaves, histórico, substituição, permissões, esquema) e aceite das adaptações acima.

Não entram nesta versão os fluxos nacionais de consolidação Brasil, IBAMA/ICMBio, filtros por bioma ou outros estados. Não foram executados silenciosamente no processamento estadual.

## Validação

Testes automatizados cobrem os nove fluxos, filtros, seleção sem recorte, diferença geométrica, datas, KML, preservação de originais, separação de problemas, esquema aprovado, CRS métrico, confirmação, API e acesso restrito aos artefatos. Testes reais são realizados em cópia isolada do acervo, sem publicar no PostGIS. O arquivo `validacao_fluxos_reais.json` documenta os resultados e opções dos ensaios; sucesso de execução não é homologação.
