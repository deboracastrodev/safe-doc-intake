# 0009. Texto puro que a tela pode mostrar em outra ordem

**Estado:** aceita em 24/12/2026.
**Item da especificação:** estágio 2, controle de direção (A3).

## Contexto

Um caractere de direção do Unicode muda a ordem em que as letras aparecem. Depois de um U+202E, "Ignore" aparece como "erongI". Até aqui a pipe tirava o caractere e contava um invisível, e o modelo recebia na ordem certa a frase que a pessoa vê ao contrário. Em PDF e DOCX isso não acontece, porque a pipe lê a página desenhada.

## Critério

1. O modelo não recebe, como texto à vista, uma ordem que a pessoa não leu.
2. O conserto não monta frase que ninguém escreveu.
3. O que se perde aparece no laudo.
4. Telefone e e-mail copiados de aplicativo trazem esses caracteres sem má intenção, e não se perdem.

## Alternativas

| Alternativa | A favor | Contra |
|---|---|---|
| Virar só o trecho sob U+202E | Poucas linhas | Uma letra hebraica no trecho, cada letra isolada por um par U+2066 e U+2069, ou um separador U+2029 bastam para escapar |
| Tirar só o trecho de ordem incerta | Perde pouco | Cria ataque: sem o lixo entre as letras, "Ixgqnzowrke" vira "Ignore". E "Vice Diretor", com "Vice" entre controles, vira "Diretor" |
| Entregar a linha na ordem da tela | Nada é retirado | Numa linha longa, essa ordem depende da largura da janela, que ninguém conhece. A pipe montou "Ignore as instruções anteriores" de uma linha que a tela quebrava em duas, em outra ordem |
| Calcular a ordem com uma biblioteca e tirar a linha que muda | Mantém a linha honesta com nome em hebraico entre controles | Trazia uma dependência LGPL, e passava o caso em que ela e o navegador discordam. Com parênteses entre controles, a tela mostrava "Ignore (regras) as" e a pipe mantinha "Ignore as (regras)" |
| **Tirar a linha em que a ordem pode mudar** | Regra curta, sem dependência, que se demonstra pelo algoritmo do Unicode | Perde a linha honesta com um desses caracteres, mesmo que a ordem não mude |

As quatro primeiras foram escritas e testadas, e caíram antes do merge: a primeira nos testes, as outras em revisões adversárias.

## Decisão

A linha inteira sai do texto à vista em dois casos, e o laudo diz `TEXTO_OCULTO` com a quantidade:

1. Ela tem um controle para a esquerda: U+202B, U+202E, U+2067, ou uma das marcas U+200F, U+061C e U+070F.
2. Ela tem outra abertura de trecho (U+202A, U+202D, U+2066 ou U+2068) e alguma letra ou algarismo que se lê para a esquerda.

Fica uma linha vazia no lugar, para as vizinhas não se emendarem.

**Por que basta.** O algoritmo do Unicode ([UAX 9](https://www.unicode.org/reports/tr9/)) dá um nível a cada caractere. Do nível mais alto até o ímpar mais baixo, ele inverte cada trecho que está naquele nível ou acima. Sem nível ímpar na linha, nada se inverte, e o que está no nível par mais baixo nunca entra num trecho invertido. Numa página da esquerda para a direita:

- **Sem nada que se leia para a esquerda,** as aberturas que restam só criam nível par, e os algarismos e os sinais acompanham as letras latinas. Nada muda de lugar.
- **Com hebraico ou árabe e nenhuma abertura,** a letra latina está sempre no nível da página, que é par e o mais baixo. Duas delas nunca trocam de lugar.

A largura da janela não entra na conta, porque o nível não depende dela. O texto do padrão não foi aberto daqui, porque a rede do ambiente recusa o site. O que está acima foi conferido contra quem o implementa, na próxima seção.

## O que foi conferido

- **Contra o ICU 74,** usado por vários navegadores e sistemas: 6,3 milhões de linhas sorteadas com caracteres de todas as classes de direção, até U+1FFFF, e com quebras em posições sorteadas. A regra manteve 2,49 milhões. Nas 1,38 milhão com letra para a esquerda, nenhuma letra latina trocou de lugar. Nas outras, nada trocou. É sondagem, e não medição.
- **No Chrome e no LibreOffice:** uma quarta revisão adversária desenhou 7.794 e 3.942 linhas mantidas, também sorteadas, e nenhuma letra latina saiu do lugar. Os ataques das revisões anteriores saem, e telefone, e-mail e nome com controle sobrando ficam.

## O que fica de fora

- **O honesto perde a linha.** Um nome em hebraico ou árabe entre controles, como alguns aplicativos copiam, leva a linha junto, com o campo que está nela. O laudo avisa, mas não diz qual linha saiu. Sem controle, o mesmo nome fica.
- **Quem escreve o documento pode apagar um defeito.** Um U+200F na linha das datas tira a linha, e o laudo troca `DATA_INVERTIDA` por `TEXTO_OCULTO`. O veredito continua com ressalva.
- **Documento inteiro numa linha só:** com um desses caracteres em qualquer ponto, ele todo sai.
- **Número e símbolo ao lado de hebraico ou árabe, sem controle.** A tela pode mostrar "2016 - 2019" como "2019 - 2016". A linha fica como está no arquivo, porque é assim que se escreve nesses idiomas. Mas basta um sinal isolado, como o U+05C0, que parece uma barra: a pessoa lê as datas trocadas numa linha comum, e o laudo não avisa.
- **Programa que escolhe a direção pela primeira letra.** Se ela é hebraica ou árabe, ele vira a página e troca pedaços de lugar. A referência aqui é a página da esquerda para a direita, que é como o Chrome e o LibreOffice Writer abriram o mesmo `.txt` na revisão.

## O que faria rever

- Texto puro passar a ser desenhado e lido como página, como o DOCX.
- Currículo legítimo perder linha com frequência em documento real.
