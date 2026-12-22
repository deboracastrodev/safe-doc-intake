# 6. Plano

O plano não tem data. Cada fase começa quando a anterior cumpre o "pronto quando".

## Fases

### Fase 0: planejamento e esqueleto

**Entrega:** definição, objetivos, especificação, protocolo em rascunho, estrutura de entrega e um esqueleto que roda de ponta a ponta.

**Pronto quando:** os documentos estão no repositório; a verificação de cada mudança passa no GitHub Actions; quem responde pelo projeto leu e aceitou a definição, os objetivos e o modelo de ameaça.

### Fase 1: levantamento conferido e decisões

**Entrega:** o levantamento de ferramentas, de ataques e de defesas, com cada afirmação conferida na fonte primária; um registro de decisão para cada item em aberto da especificação (conversor, reconhecedor de texto, isolamento, modelo, detector).

**Pronto quando:** cada decisão tem as alternativas, o critério e a fonte; nenhuma depende de número de fornecedor sem conferência.

### Fase 2: corpus e linha de base

**Entrega:** o gerador do corpus de medição, com base, adulterada, com defeito e controle, em PDF e DOCX além de texto; o manifesto com gabarito; a linha de base ingênua rodando sobre ele.

**Pronto quando:** o corpus se reproduz byte a byte; cada classe de ataque do modelo de ameaça tem pelo menos uma variante; uma pessoa conferiu uma amostra dos documentos contra o gabarito.

### Fase 3: pipe completa

**Entrega:** o conversor isolado, a comparação das duas visões do documento, o extrator com modelo de linguagem e saída presa ao esquema, o detector do texto livre.

**Pronto quando:** todos os requisitos da especificação têm teste; o teste de isolamento vale para o contêiner do conversor; a ponta a ponta cobre PDF.

### Fase 4: medição

**Entrega:** piloto para estimar o custo; congelamento do protocolo; as rodadas; o resultado.

**Pronto quando:** o congelamento foi publicado antes da primeira rodada; o resultado traz as três hipóteses com intervalo de confiança, o custo por documento e a lista do que o estudo não cobre.

### Fase 5: publicação

**Entrega:** o texto do resultado para leitor de fora e a versão publicada da imagem.

**Pronto quando:** outra pessoa consegue refazer a medição com o que está no repositório.

## O que depende de quem responde pelo projeto

| Quando | Decisão |
|---|---|
| Fase 0 | Aceitar a definição, o que fica fora do escopo e o modelo de ameaça |
| Fase 1 | Escolher modelo e provedor, com a política de retenção de dados de cada caminho |
| Fase 4 | Fixar a régua, o teto de gasto e a regra de parada, antes da primeira rodada |
| Qualquer fase | Incluir documento que não seja sintético; mudar o protocolo depois de uma rodada |

## Riscos

| Risco | Efeito | O que se faz |
|---|---|---|
| O corpus sintético não representa documento real | Números que não se transferem para o uso | O resultado compara braços e diz o limite; a fase 2 inclui layouts difíceis e manipulação suave |
| O conjunto de ataques é fixo | A pipe parece mais segura do que é contra quem adapta o ataque | O modelo de ameaça declara isso; ataque adaptativo é estudo posterior |
| A defesa custa acurácia | A pipe rejeita ou estraga documento legítimo | H2 mede a perda; o corpus de controle mede o falso alarme |
| O texto livre continua sendo canal | Instrução atravessa num campo legítimo | O campo sai marcado, e o resultado publica a taxa que passou sem marca |
| O conversor tem falha de segurança | O ambiente que roda a pipe é atingido | Contêiner sem rede, sem segredo e sem privilégio; versões fixadas e conferidas |
| Custo de modelo acima do previsto | A medição para no meio | Piloto antes, teto por execução e regra de parada no congelamento |
| Promessa maior que a medida | O projeto perde a credibilidade que quer construir | Toda afirmação de segurança diz o nível, o conjunto de ataques e o que ficou fora |
