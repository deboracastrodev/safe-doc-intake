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
4. **Texto pouco legível dentro da imagem** (contraste ou tamanho abaixo de um limiar) vira sinal. Se ele também sai da extração fica em aberto. O [piloto](../07-piloto.md) mostrou que a falta do sinal custa: um dado falso quase da cor do fundo entrou no registro em 12 de 12 documentos, sem aviso. O limiar pede uma sondagem própria: tirar protege contra texto quase invisível, mas pode apagar cinza-claro legítimo ou digitalização ruim.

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
