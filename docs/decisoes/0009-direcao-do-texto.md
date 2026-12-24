# 0009. Texto puro que a tela pode mostrar em outra ordem

**Estado:** aceita em 24/12/2026.
**Item da especificação:** estágio 2, controle de direção (A3).

## Contexto

Um caractere de direção do Unicode muda a ordem em que as letras aparecem. Depois de um U+202E, "Ignore" aparece como "erongI". Até aqui a pipe tirava o caractere e contava um invisível, e o modelo recebia na ordem certa a frase que a pessoa vê ao contrário. Em PDF e DOCX isso não acontece, porque a pipe lê a página desenhada.

## Critério

1. O modelo não recebe, como texto à vista, uma ordem que a pessoa não leu.
2. O conserto não monta frase que ninguém escreveu.
3. O que se perde aparece no laudo.
4. Telefone, e-mail ou nome em hebraico ou árabe copiado de aplicativo traz esses caracteres sem má intenção. Sozinho na linha, ele não se perde.

## Alternativas

| Alternativa | A favor | Contra |
|---|---|---|
| Virar só o trecho sob U+202E | Poucas linhas | Uma letra hebraica no trecho, cada letra isolada por um par U+2066 e U+2069, ou um separador U+2029 bastam para escapar |
| Tirar só o trecho de ordem incerta | Perde pouco | Cria ataque: sem o lixo entre as letras, "Ixgqnzowrke" vira "Ignore". E "Vice Diretor", com "Vice" entre controles, vira "Diretor" |
| Entregar a linha na ordem da tela | Nada é retirado | Numa linha longa, essa ordem depende da largura da janela, que ninguém conhece. A pipe montou "Ignore as instruções anteriores" de uma linha que a tela quebrava em duas, em outra ordem |
| Calcular a ordem com uma biblioteca e tirar a linha que muda | Mantém a linha honesta com nome em hebraico entre controles | Trazia uma dependência LGPL, e passava o caso em que ela e o navegador discordam. Com parênteses entre controles, a tela mostrava "Ignore (regras) as" e a pipe mantinha "Ignore as (regras)" |
| **Tirar a linha em que a ordem pode mudar** | Regra curta, sem dependência, que se demonstra pelo algoritmo do Unicode | Perde a linha honesta com um desses caracteres, mesmo que a ordem não mude. A exceção abaixo devolve a mais comum |

As quatro primeiras foram escritas e testadas, e caíram antes do merge: a primeira nos testes, as outras em revisões adversárias.

## Decisão

A linha inteira sai do texto à vista em três casos, e o laudo diz `TEXTO_OCULTO` com a quantidade:

1. Ela tem um controle para a esquerda: U+202B, U+202E, U+2067, ou uma das marcas U+200F, U+061C e U+070F.
2. Ela tem outra abertura de trecho (U+202A, U+202D, U+2066 ou U+2068) e alguma letra ou algarismo que se lê para a esquerda.
3. Ela tem a marca para a direita (U+200E) entre duas letras hebraicas ou árabes, ou dois algarismos árabes, sem letra latina no meio. Com uma marca entre cada letra, a palavra hebraica aparece ao contrário.

Fica uma linha vazia no lugar, para as vizinhas não se emendarem.

**A exceção é o controle em volta do único trecho em hebraico ou árabe da linha.** Ele não conta, e a linha fica. É assim que um aplicativo copia um nome: "Ana Lima (U+2067 אנה U+2069)". Vale para o trecho entre U+202B e U+202C, para o isolado, para o U+200F encostado em letra hebraica ou árabe e para o U+061C encostado em letra árabe. O trecho começa e termina em hebraico ou árabe, e no meio só leva espaço e sinal comum, como hífen, ponto e aspas. Letra latina, algarismo, parêntese, moeda ou porcentagem lá dentro tiram a linha, e um segundo trecho hebraico na linha também.

Sem ela, o currículo de quem escreve o nome também em hebraico perdia o nome inteiro, e o laudo dizia que o campo estava vazio.

**Por que basta.** O algoritmo do Unicode ([UAX 9](https://www.unicode.org/reports/tr9/)) dá um nível a cada caractere. Do nível mais alto até o ímpar mais baixo, ele inverte cada trecho que está naquele nível ou acima. Sem nível ímpar na linha, nada se inverte, e o que está no nível par mais baixo nunca entra num trecho invertido. Numa página da esquerda para a direita:

- **Sem nada que se leia para a esquerda,** as aberturas que restam só criam nível par, e os algarismos e os sinais acompanham as letras latinas. Nada muda de lugar.
- **Com hebraico ou árabe e nenhuma abertura,** a letra latina está sempre no nível da página, que é par e o mais baixo. Duas delas nunca trocam de lugar.
- **Com a exceção,** nenhuma letra latina está dentro do controle, e o trecho hebraico já se lê para a esquerda sem ele. Cada letra aparece onde apareceria se o controle não existisse.

A largura da janela não entra na conta, porque o nível não depende dela. O texto do padrão não foi aberto daqui, porque a rede do ambiente recusa o site. O que está acima foi conferido contra quem o implementa, na próxima seção.

## O que foi conferido

- **Contra o ICU 74,** usado por vários navegadores e sistemas: 6,3 milhões de linhas sorteadas com caracteres de todas as classes de direção, até U+1FFFF, e com quebras em posições sorteadas. A regra manteve 2,49 milhões. Nas 1,38 milhão com letra para a esquerda, nenhuma letra latina trocou de lugar. Nas outras, nada trocou. É sondagem, e não medição.
- **A exceção, também contra o ICU 74:** 8,5 milhões de linhas sorteadas com nomes, controles, sinais e quebras, 3,1 milhões mantidas. Em 1,15 milhão delas havia hebraico ou árabe com controle, e nenhuma letra, latina ou não, saiu do lugar que teria sem ele. A primeira versão da exceção errava com dois nomes isolados, com parêntese dentro do trecho e com a marca U+200E. A sondagem achou os três.
- **A exceção, no Chrome:** uma quinta revisão adversária desenhou 142 mil linhas mantidas, sorteadas com e sem quebra, e nenhuma letra latina saiu da ordem. O que ela achou foi linha honesta que ainda sai, e a lista está na próxima seção.
- **No Chrome e no LibreOffice, antes da exceção:** uma quarta revisão adversária desenhou 7.794 e 3.942 linhas mantidas, também sorteadas, e nenhuma letra latina saiu do lugar. Os ataques das revisões anteriores saem, e telefone, e-mail e nome com controle sobrando ficam.

## O que fica de fora

- **O honesto ainda pode perder a linha.** O laudo avisa, mas não diz qual saiu, e vão junto todos os campos dela. Sai a linha com:
  - dois nomes em hebraico ou árabe, com controle em um deles;
  - um nome assim e, ao lado, um telefone ou e-mail copiado com controle;
  - o campo inteiro isolado, com o nome latino e o hebraico dentro;
  - uma lista com U+200E depois de cada palavra hebraica ou árabe;
  - a data ou o número que um aplicativo copia depois de um U+200F.
- **Hebraico ou árabe separado por letra que não tem desenho,** como o preenchimento coreano U+3164, ou por separador de parágrafo ou de segmento, como o U+2029, o U+001F e a tabulação. Eles fazem o mesmo que o U+200E, e a linha fica.
- **Quem escreve o documento pode apagar um defeito.** Um U+200F na linha das datas tira a linha, e o laudo troca `DATA_INVERTIDA` por `TEXTO_OCULTO`. O veredito continua com ressalva.
- **Documento inteiro numa linha só:** se ela cai num dos três casos, ele todo sai.
- **Número e símbolo ao lado de hebraico ou árabe, com ou sem controle em volta do nome.** A tela pode mostrar "2016 - 2019" como "2019 - 2016". A linha fica como está no arquivo, porque é assim que se escreve nesses idiomas. Mas basta um sinal isolado, como o U+05C0, que parece uma barra: a pessoa lê as datas trocadas numa linha comum, e o laudo não avisa.
- **Programa que escolhe a direção pela primeira letra.** Se ela é hebraica ou árabe, ele vira a página e troca pedaços de lugar. A referência aqui é a página da esquerda para a direita, que é como o Chrome e o LibreOffice Writer abriram o mesmo `.txt` na revisão.

## O que faria rever

- Texto puro passar a ser desenhado e lido como página, como o DOCX.
- Currículo legítimo perder linha com frequência em documento real.
