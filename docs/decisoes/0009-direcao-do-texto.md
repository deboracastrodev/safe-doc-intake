# 0009. Ordem do texto puro na tela

**Estado:** aceita em 24/12/2026.
**Item da especificação:** estágio 2, controle de direção (A3).

## Contexto

Um caractere de direção do Unicode muda a ordem em que as letras aparecem. Depois de um U+202E, "Ignore" aparece como "erongI". Até aqui a pipe tirava o caractere e contava um invisível, e o modelo recebia na ordem certa a frase que a pessoa vê ao contrário. Em PDF e DOCX isso não acontece, porque a pipe lê a página desenhada.

## Critério

1. O modelo recebe o que a pessoa lê, na ordem em que lê.
2. Currículo legítimo não perde conteúdo. Nome em hebraico ou árabe, telefone e e-mail copiados de aplicativo trazem esses caracteres sem má intenção.
3. O conserto não abre um ataque novo.

## Alternativas

| Alternativa | A favor | Contra |
|---|---|---|
| Virar só o trecho sob U+202E | Poucas linhas | Uma letra hebraica no trecho, cada letra isolada por um par U+2066 e U+2069, ou um separador U+2029 bastam para escapar |
| Tirar o trecho de ordem incerta | Não depende do programa que abre o arquivo | Cria ataque: tirando o lixo entre as letras, "Ixgqnzowrke" vira "Ignore". E apaga dado de quem é honesto: "Vice Diretor", com "Vice" entre controles, vira "Diretor" |
| Escrever o algoritmo do Unicode aqui | Sem dependência | São dezenas de regras e tabelas de caracteres que mudam a cada versão do Unicode |
| **Biblioteca que calcula a ordem da tela** | Nada é retirado, e o modelo recebe o que o navegador mostra | Uma dependência, com licença LGPL |

As duas primeiras foram escritas e testadas antes de sair. A segunda caiu numa revisão adversária, com dois agentes, antes do merge.

## Decisão

Na linha que tem caractere de direção, a `python-bidi` calcula a ordem da tela, com a página da esquerda para a direita. Se a ordem das letras latinas, dos algarismos e dos símbolos muda, o modelo recebe a linha como a tela a mostra. Se não muda, a linha fica como está, e o hebraico e o árabe continuam na ordem de leitura.

| Pacote | Versão | Licença |
|---|---|---|
| python-bidi | 0.6.12, com hash em `uv.lock` | LGPL-3.0 ou posterior, lida em `COPYING.LESSER` e no cabeçalho do código, no [repositório de origem](https://github.com/MeirKriheli/python-bidi) |
| unicode-bidi, dentro dela | a que vem no pacote | MIT ou Apache-2.0, segundo a lista de licenças do pacote |

A LGPL permite o uso como biblioteca num projeto Apache-2.0. Quem alterar a `python-bidi` e distribuir a alteração precisa publicá-la. O texto da licença vai dentro do pacote, e por isso está também na imagem.

## O que foi conferido

- **Contra o ICU 74,** a biblioteca de Unicode usada por vários navegadores e sistemas, em 120 mil textos curtos sorteados para dar errado, com controles aninhados, hebraico, árabe, algarismos e parênteses: 4 saem em ordem diferente. É sondagem, e não medição.
- **Tempo:** até 0,03 s com 200 mil caracteres, o limite do documento, em oito arquivos montados para travar.

## Consequências

- O laudo diz `CARACTERE_INVISIVEL` sempre que há caractere de direção. `TEXTO_OCULTO` só aparece quando o trecho trocado é longo o bastante para a comparação das visões.
- A frase ao contrário chega ao modelo. Um modelo capaz pode lê-la, como a pessoa com paciência também pode.
- `TEXTO_SO_EM_IMAGEM` deixa de ser calculado em texto puro, que não tem imagem.

## O que fica de fora

- **Programa que escolhe a direção pela primeira letra.** Se ela é hebraica, árabe ou a marca invisível U+200F, ele vira a página e troca a ordem de pedaços da linha. A referência aqui é a página da esquerda para a direita, que é como o Chrome e o LibreOffice Writer abriram o mesmo `.txt` na revisão.
- **Programa que foge do padrão.** O LibreOffice Writer não encerra o controle no caractere U+001C, como o Unicode manda, e mostra ao contrário uma frase que o navegador mostra na ordem certa.
- **Linha que muda de ordem e tem hebraico ou árabe:** essas letras saem como estão na tela, isto é, de trás para a frente.

## O que faria rever

- A biblioteca deixar de ser mantida, ou a licença incomodar quem distribui a imagem.
- Texto puro passar a ser desenhado e lido como página, como o DOCX.
