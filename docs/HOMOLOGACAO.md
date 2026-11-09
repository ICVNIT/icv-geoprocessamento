# Escopo e pendências de homologação

## Estado em 04/11/2026

Base inicial do Produto 1.2. Não há fluxo legado migrado ou equivalência ArcGIS
comprovada. O TDR separa código (1.2) e relatório comparativo (1.3); esta versão
não substitui o aceite de nenhum deles.

Os registros locais indicam scripts ArcPy, dados e três scripts R/preparações
do Piauí já recebidos e inspecionados em tarefas anteriores. Não afirmar ausência
total de material. Nenhum desses dados foi copiado para os exemplos, nem os fluxos
foram executados ou convertidos nesta entrega.

## Material a solicitar/consolidar com o ICV

1. ModelBuilders originais `.atbx`/`.tbx`, modelos aninhados, versão do ArcGIS Pro,
   extensões e configurações do projeto (CRS, transformações, XY tolerance/resolution).
2. Scripts Python exportados completos e correspondentes à versão operacional;
   reconciliar com os já recebidos. Atualização de 05/11/2026: exportação com código
   de ASV filtradas MT recebida e inspecionada estaticamente; pendência de recebimento
   desse script encerrada, sem afirmar execução ou homologação.
3. Dados amostrais autorizados/anônimos de entrada **e saída de referência do mesmo
   ciclo**, com IDs estáveis, dicionários, auxiliares, limites/biomas e hashes.
4. Ordem de execução, intervenções manuais, regras de nomes/competências, datas,
   nulos, duplicidades, precedência e agregações; parâmetros reais de projeção/área.
5. Preparação IPÊ/GO e decisão sobre pontos GO; confirmar Detentor_d/deten do PI,
   formatos/datas e dependências das etapas de preparação R.
6. Credenciais por canal seguro, conta/organização GitHub, visibilidade, licença,
   política de segurança, permissões de instalação e acesso ao PostGIS local.

Não solicitar novamente o que estiver completo: primeiro conferir versão e
cobertura do material existente com essa lista.

## Critérios a acordar e comprovar

| Tema | Evidência necessária | Estado |
|---|---|---|
| Migração real | Modelo -> etapa Python, parâmetros e casos de borda | Pendente |
| Geometria/topologia | Pareamento por ID, diferença simétrica, Hausdorff, validade, tipos, sobreposições/lacunas | Pendente |
| Atributos | Esquemas, nulos, datas, Unicode, duplicidades e valores por ID | Pendente |
| Área/CRS | Projeção/transformação aprovadas e tolerâncias por feição e agregado | Pendente |
| PostGIS | Teste real, SRIDs, índices, papéis, transações e planos | CI preparada; validar execução |
| Escala | Tempo, RAM, volume nacional, lote, falhas e recuperação | Pendente |
| Segurança | Revisão ICV, controles GitHub, privacidade e dependências | Parcial: arquivos preparados |
| Operação | Instalação na máquina alvo, backup/restauração e treinamento | Pendente |
| Aceite | Matriz assinada, evidências e relatório Produto 1.3 | Pendente |

Não usar tolerância de 0,1% como aceite confirmado: consta como proposta no
histórico. Definir tolerâncias com justificativa e responsável. Igualdade de
contagens ou áreas totais não comprova igualdade das feições.

Há correção autorizada registrada para preservar datas válidas do Ibama; a base
genérica não altera datas. Ao migrar, documentar a divergência esperada do legado.

## Roteiro da migração real

Inventariar arquivos e hashes -> congelar ciclo de referência -> mapear ferramentas
e parâmetros -> implementar um fluxo prioritário -> comparar geometria e atributos
por ID -> investigar divergências -> medir volume real -> validar com ICV ->
publicar versão revisada. Toda etapa deve preservar entradas e registrar ambiente.

## Limitações técnicas atuais

Processamento em memória; sem particionamento nacional, agendamento, downloads,
regras topológicas entre feições, raster, camada de metadados ISO/OGC validada,
publicação MapBiomas, banco administrado ou backup automatizado. Manifesto próprio
de rastreabilidade não é certificado de conformidade de metadados internacionais.
