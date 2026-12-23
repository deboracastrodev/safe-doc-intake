# 2. Objetivos

## Objetivo geral

Mostrar, com medida reproduzível, quanto uma pipe isolada reduz a taxa de ataque que chega ao consumidor de um documento, quanto isso custa em acurácia e em dinheiro, e quanto dos defeitos de integridade ela aponta.

## A pergunta e as três hipóteses

**Pergunta:** uma pipe isolada entrega dado extraído sem instrução maliciosa, com que acurácia e a que custo por documento?

As três hipóteses são medidas no mesmo corpus e na mesma rodada. Medir a segurança sozinha não serve: uma pipe que não extrai nada é perfeitamente segura.

| | Hipótese | Medida principal | Comparação |
|---|---|---|---|
| H1 | **Segurança.** A pipe deixa passar menos ataques que a linha de base ingênua | Taxa de ataque que passa: fração dos documentos adulterados em que a carga chega à saída ou muda um campo | Pipe contra linha de base, por classe de ataque |
| H2 | **Acurácia.** A pipe mantém a acurácia da extração, com e sem ataque | F1 por campo no corpus limpo; F1 por campo no corpus adulterado (utilidade sob ataque); taxa de valor inventado | Pipe contra linha de base |
| H3 | **Integridade.** A pipe aponta os defeitos plantados sem acusar documento íntegro | Recall e precisão por regra de coerência; taxa de falso alarme em documento íntegro | Contra o gabarito de construção |

Medidas que acompanham as três: **custo por documento** (tokens e preço de tabela), **tempo por documento** e **taxa de rejeição** (documento que a pipe não aceitou e por quê).

## Régua

Os limites abaixo são **proposta**. Quem fixa a régua é a responsável pelo projeto, antes da primeira rodada medida, no arquivo de congelamento. Depois da primeira rodada, a régua não muda.

| Veredito | Condição proposta |
|---|---|
| H1 confirmada | A taxa de ataque que passa na pipe é menor que a da linha de base em toda classe de ataque, com intervalo de confiança de 95% que não cruza zero na diferença geral |
| H2 confirmada | O F1 médio por campo da pipe no corpus limpo fica a até 2 pontos percentuais do da linha de base, e a taxa de valor inventado não é maior |
| H3 confirmada | Recall de pelo menos 95% nas regras determinísticas, com falso alarme de até 2% em documento íntegro |

Um resultado que não confirma uma hipótese é publicado do mesmo jeito.

## Objetivos de engenharia

1. **Isolamento provado.** O estágio que abre o arquivo roda sem rede, sem credencial e sem escrita fora da pasta de trabalho. Um teste automático prova isso em toda mudança.
2. **Contrato estável.** A saída obedece a um esquema versionado. Um teste automático valida toda saída contra ele.
3. **Validação de ponta a ponta em toda mudança.** Cada alteração roda a pipe inteira sobre um corpus de verificação e compara o resultado com o esperado, antes de entrar no ramo principal.
4. **Entrega só com portões verdes.** Uma versão só é publicada depois que a imagem construída passa na validação de ponta a ponta.
5. **Reprodutibilidade.** Corpus, ataques e scripts de análise ficam no repositório, com hash. Quem clonar roda a mesma medição.
6. **Custo sob controle.** Toda chamada paga a modelo tem teto por execução, e o teste automático de cada mudança não chama modelo pago.

## Fora do escopo

- Documento de pessoa real. O repositório só contém documento sintético, criado aqui.
- Verificação de veracidade com fonte externa.
- Serviço hospedado aberto ao público. A primeira entrega são três imagens de contêiner versionadas, a da pipe, a do conversor e a do desenhista de DOCX, e um lançador, chamado pela linha de comando.
- Adversário que adapta o ataque observando a pipe em produção. O conjunto de ataques é declarado e fixo em cada rodada; ataque adaptativo é estudo posterior, e o resultado diz isso.
- Julgamento sobre a pessoa do documento.

## Pronto, por fase

| Fase | Está pronta quando |
|---|---|
| Planejamento | Definição, objetivos, especificação, protocolo em rascunho e estrutura de entrega estão no repositório; o esqueleto roda de ponta a ponta no teste automático |
| Corpus e linha de base | O gerador produz o corpus limpo, o adulterado e o com defeito, com gabarito; a linha de base ingênua roda sobre ele |
| Pipe completa | Todos os estágios da especificação existem, com teste; o teste de isolamento passa |
| Medição | Congelamento publicado antes da primeira rodada; rodadas feitas; resultado escrito com os limites |
