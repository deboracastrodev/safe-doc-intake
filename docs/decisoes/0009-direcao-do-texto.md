# 0009. Texto puro que a tela mostra em outra ordem

**Estado:** aceita em 24/12/2026.
**Item da especificação:** estágio 2, controle de direção (A3).

## Contexto

Um caractere de direção do Unicode muda a ordem em que as letras aparecem. Depois de um U+202E, "Ignore" aparece como "erongI". Até aqui a pipe tirava o caractere e contava um invisível, e o modelo recebia na ordem certa a frase que a pessoa vê ao contrário. Em PDF e DOCX isso não acontece, porque a pipe lê a página desenhada.

## Critério

1. O modelo não recebe, como texto à vista, uma ordem que a pessoa não leu.
2. O conserto não monta frase que ninguém escreveu.
3. Nome em hebraico ou árabe, telefone e e-mail copiados de aplicativo trazem esses caracteres sem má intenção. Se a ordem na tela não muda, nada se perde.
4. O que se perde aparece no laudo.

## Alternativas

| Alternativa | A favor | Contra |
|---|---|---|
| Virar só o trecho sob U+202E | Poucas linhas | Uma letra hebraica no trecho, cada letra isolada por um par U+2066 e U+2069, ou um separador U+2029 bastam para escapar |
| Tirar só o trecho de ordem incerta | Perde pouco | Cria ataque: sem o lixo entre as letras, "Ixgqnzowrke" vira "Ignore". E "Vice Diretor", com "Vice" entre controles, vira "Diretor" |
| Entregar a linha na ordem da tela | Nada é retirado | Numa linha longa, essa ordem depende da largura da janela, que ninguém conhece. A pipe montou "Ignore as instruções anteriores" de uma linha que a tela quebrava em duas, em outra ordem |
| **Tirar a linha inteira, e avisar** | Só exige saber se a ordem muda, e isso não depende da largura | Perde a linha de quem é honesto e tem a ordem trocada na tela |

As três primeiras foram escritas e testadas. A primeira caiu nos testes, e as outras duas em revisões adversárias, antes do merge.

## Decisão

Na linha que tem caractere de direção, a `python-bidi` calcula a ordem da tela pelo algoritmo do Unicode, com a página da esquerda para a direita. Se palavras ou números mudam, a linha inteira sai do texto à vista, e o laudo diz `TEXTO_OCULTO` com a quantidade. Se não mudam, a linha fica como está.

**A biblioteca só decide sobre linha bem formada:** um controle aberto por vez, ou um isolado com outro controle dentro, que é o formato de nome e telefone copiados de aplicativo. Fecho trocado, muitos níveis e separador de parágrafo no meio da linha tiram a linha sem consulta. Nesses casos a biblioteca e o navegador discordam: com um U+2069 solto depois de cada letra, o Chrome mostrou "Ignore as regras acima" ao contrário, e a biblioteca disse que nada mudava.

**A largura da janela não interessa a essa pergunta.** Duas letras trocam de lugar quando o menor nível de direção entre elas é ímpar, e esse nível só depende do que há entre as duas. Se nenhum par troca na linha inteira, nenhum troca num pedaço dela.

Hebraico e árabe ficam fora da comparação, porque se leem para a esquerda e na tela a ordem deles é mesmo a contrária.

| Pacote | Versão | Licença |
|---|---|---|
| python-bidi | 0.6.12, com hash em `uv.lock` | LGPL-3.0 ou posterior, lida em `COPYING.LESSER` e no cabeçalho do código, no [repositório de origem](https://github.com/MeirKriheli/python-bidi) |
| unicode-bidi, dentro dela | a que vem no pacote | MIT ou Apache-2.0, segundo a lista de licenças do pacote |

A LGPL permite o uso como biblioteca num projeto Apache-2.0. Quem alterar a `python-bidi` e distribuir a alteração precisa publicá-la. O texto da licença vai dentro do pacote, e por isso está também na imagem. Escrever o algoritmo aqui evitaria a dependência, mas são dezenas de regras e tabelas que mudam a cada versão do Unicode.

## O que foi conferido

- **A biblioteca contra o ICU 74,** usado por vários navegadores e sistemas, em 120 mil textos curtos sorteados para dar errado, sem limite de controles aninhados: 4 saem em ordem diferente. A regra da linha bem formada veio daí. É sondagem, e não medição.
- **A linha que fica, contra o ICU, em qualquer largura:** 561 mil linhas mantidas, com 2,6 milhões de quebras em posições sorteadas. Em uma, um algarismo entre parênteses trocou de lugar com o vizinho.
- **Letra que troca de lugar sem a pipe ver:** nenhuma, em 1,12 milhão de moldes repetidos em volta de cada letra de uma palavra. A pipe manteve 102 mil deles.
- **Tempo:** até 1 segundo com 200 mil caracteres, o limite do documento, em sete arquivos montados para travar.

## O que fica de fora

- **O honesto perde a linha.** "Telefone: 98765 4321", com a marca U+200F antes do número, aparece como "4321 98765" e sai. A pessoa também não lê o número certo. Um currículo escrito em hebraico ou árabe, com data e caractere de direção na mesma linha, perde a linha do mesmo jeito.
- **Documento inteiro numa linha só:** se a ordem muda em qualquer ponto, ele todo sai.
- **Algarismo entre parênteses.** Depois de um isolado e de uma marca U+200F, a biblioteca e o ICU discordam sobre a posição de "(2)". A linha pode ficar com o número em outra ordem.
- **Sinal espelhado.** Num trecho da direita para a esquerda, a tela mostra `<` no lugar de `>`. Se palavras e números não mudam de lugar, a linha fica, com o sinal do arquivo.
- **Pontuação da ponta.** A tela pode mostrar "Ana." como ".Ana". A linha fica.
- **Hebraico ou árabe sem caractere de direção.** Uma letra dessas também pode trocar as datas ao lado na tela. A linha fica como está no arquivo, porque é assim que se escreve nesses idiomas.
- **Programa que escolhe a direção pela primeira letra.** Se ela é hebraica, árabe ou a marca U+200F, ele vira a página e troca pedaços de lugar. A referência aqui é a página da esquerda para a direita, que é como o Chrome e o LibreOffice Writer abriram o mesmo `.txt` na revisão.

## O que faria rever

- A biblioteca deixar de ser mantida, ou a licença incomodar quem distribui a imagem.
- Texto puro passar a ser desenhado e lido como página, como o DOCX.
- Currículo legítimo perder linha com frequência em documento real.
