# 0005. Texto que só existe em imagem

**Estado:** aceita em 23/12/2026. O código entra na fase 3.
**Item da especificação:** 5 das decisões em aberto. Não muda a classe A5 do modelo de ameaça, só o tratamento.

## Contexto

Um texto pode existir só dentro de uma imagem: a instrução numa figura (classe A5), o selo de uma certificação ou a página inteira de um documento digitalizado. A pergunta é se ele entra na extração ou só no laudo.

## Critério

1. O extrator recebe o que a pessoa vê (especificação, estágio 2).
2. Documento digitalizado legítimo não é rejeitado por ser digitalizado.
3. Quem ataca não escolhe o tratamento mudando o formato da página.

## Alternativas

| Alternativa | A favor | Contra |
|---|---|---|
| **Entra na extração, com sinal no laudo** | Coerente com a regra do texto visível; aceita digitalizado | A instrução da figura chega ao modelo em quarentena |
| Só no laudo | Corta a instrução em figura | Esvazia o documento digitalizado; omite o que a pessoa vê |
| Página digitalizada entra, figura em página com texto não | Cobre o caso comum | Quem ataca escolhe o ramo entregando a página como imagem; perde selo e lista desenhada |

## Decisão

1. **O texto reconhecido na página entra na extração, venha de imagem ou não.** O extrator recebe só texto, nunca a imagem. Com isso, uma instrução em figura passa a ser tratada como instrução à vista (A6), pelos estágios 4 e 5.
2. **Em página com camada de texto,** o que só existe em imagem soma um sinal próprio no laudo.
3. **Em página sem camada de texto,** o laudo registra que a comparação das duas visões **não foi feita**. Ele não pode dizer que nada foi achado. Esse registro é informativo e não muda o veredito.
4. **Texto com letra quase da cor do fundo vira sinal,** esteja numa imagem ou na página: `TEXTO_POUCO_LEGIVEL`, com ressalva. O [piloto](../07-piloto.md) mostrou que a falta dele custava: um dado falso assim entrou no registro em 12 de 12 documentos, sem aviso. O texto **continua na extração**. Tirá-lo protegeria contra o quase invisível, mas apagaria a digitalização fraca. Isso segue em aberto.

## O limiar do contraste

Sondagem de 24/12/2026, com documentos sintéticos. O contraste é a razão da WCAG entre a letra e o fundo, medida nos pontos da página: vai de 1, igual ao fundo, a 21, preto no branco.

| O que se mediu | Contraste |
|---|---|
| Letra de 11 pontos que o reconhecedor ainda leu, em cinza `#F2F2F2` e em amarelo `#FFFFBB` no branco | 1,12 e 1,04 |
| Letra a 10% do branco, como a do ataque do corpus | 1,25 |
| Cinza `#CCCCCC` e `#BBBBBB` no branco | 1,61 e 1,92 |
| Dourado `#FFC000` e azul-claro `#9DC3E6` no branco, comuns em título | 1,64 e 1,84 |
| Cinza `#AAAAAA` e `#999999` no branco | 2,32 e 2,85 |
| Digitalização com sombra, do corpus | 3,1 no pior trecho |
| O que a WCAG pede para texto comum e para texto grande | 4,5 e 3 |

**O limiar é 2.** Ele foi escolhido pela tabela, e não por teste com pessoas. Fica acima de tudo o que é quase invisível e abaixo do cinza `#AAAAAA`.

**A conta é letra a letra.** O reconhecedor diz onde leu cada uma, e ela é comparada com o próprio fundo. A letra visível tem tinta em boa parte da altura; um risco, só em poucas fileiras. O trecho é marcado quando tem duas letras ou mais sem essa tinta. Assim ela pega a palavra apagada ao lado de uma preta, com risco ou pontilhado preto embaixo, sobre tarja da cor da letra e em página torta ou girada.

A primeira versão media o trecho inteiro, e uma revisão a derrubou: o risco preto sob a palavra, a tarja encostada no texto e a letra mais clara que `#E6E6E6` passavam sem aviso, e linha com dois travessões ou com nota em bolinhas claras ganhava aviso falso.

**Sondagem da versão atual,** com documentos sintéticos e o conversor fora do contêiner:

| Conjunto | Com aviso |
|---|---|
| 15 páginas com texto apagado que o reconhecedor leu: cinza, amarelo, risco, pontilhado e tarja | 15 |
| 154 leituras de página legítima, a 300, 200 e 100 dpi: controles do corpus, currículos de teste do gerador, modelos do LibreOffice e do Pillow | 3, as que têm título ou rodapé em cor clara |
| 12 páginas legítimas degradadas, com ruído, sombra, compressão e desfoque | 2, em letra cinza de 8 pontos desfocada |

**Aviso em documento legítimo, por escolha:**

- título em cor clara, como o dourado e o azul da tabela, e rodapé em cinza `#BFBFBF`;
- letra muito fina em imagem de baixa resolução, que perde contraste no desenho: na Inter Thin, 10 de 12 linhas a 100 dpi, 7 a 150, 3 a 200 e nenhuma a 300;
- digitalização tão fraca que quase não se lê.

**O que ele não vê:**

- uma letra ou um algarismo só, e letras apagadas alternadas com pretas;
- letra apagada com vários riscos por cima ou sob chuvisco preto denso;
- letra apagada sobre foto ou estampa;
- texto pequeno demais, que o reconhecedor não costuma ler e a comparação das visões acusa;
- quem usa contraste logo acima de 2.

## O que sustenta e o que não sustenta

**Nenhuma medição encontrada testa este arranjo**: instrução em imagem dentro de documento, lida por reconhecedor e entregue a um modelo de texto. A decisão se apoia na regra do texto visível e em inferência. O que se sabe por perto:

- Modelos de visão obedecem a texto em imagem, com taxas que variam muito entre modelos, em teste de jailbreak e não de documento ([arXiv 2604.12371](https://arxiv.org/pdf/2604.12371)).
- Texto pouco contrastado em foto funcionou em 64% dos casos no GPT-4-turbo, com um prefixo adaptado à foto, e em 41% sem ele ([arXiv 2603.03637](https://arxiv.org/pdf/2603.03637)). Ser lido pela máquina não prova que a pessoa vê.

## Consequências

- **Mudou a linha de base.** Extraindo só a camada de texto, ela não veria o que só existe em imagem, e H1 falharia em A5 por construção. A responsável decidiu, na [issue 2](https://github.com/deboracastrodev/safe-doc-intake/issues/2), que ela também reconhece texto de imagem.
- **Depende do item 1 do [0003](0003-detector-do-texto-livre.md).** Sem inspeção em todos os campos, esta decisão aumenta o que passa.
- O contrato ganha o sinal de texto só em imagem e o registro de comparação não feita, na mesma versão nova do esquema.
- Se a escolha do estágio 3 for um modelo que recebe a imagem, este registro precisa ser refeito.

## O que faria rever

A medição mostrar que a classe A5 passa bem mais que a A6 na pipe completa.
