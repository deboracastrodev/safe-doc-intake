# 1. Definição

## O problema

Um sistema que recebe documentos de desconhecidos e os entrega a um modelo de linguagem herda três riscos de uma vez:

1. **Conteúdo malicioso.** O arquivo pode trazer instrução escrita para o modelo e invisível para a pessoa (texto oculto, metadado, caractere invisível, texto que só existe em imagem), ou pode atacar o próprio programa que o abre (script, anexo embutido, arquivo malformado).
2. **Dado errado.** A conversão e a extração erram: trocam um campo, perdem uma data, inventam um valor que não está no documento.
3. **Dado incoerente ou de baixa qualidade.** O documento pode estar ilegível, ser de outro tipo, ou trazer informação que não fecha, como um período que termina antes de começar.

Quem consome o dado extraído costuma tratar os três como um só passo, chamado "ler o documento", e confiar no resultado. A consequência é que uma instrução escondida num arquivo chega a um modelo com poder de ação, ou um valor inventado chega a um banco de dados como fato.

## O que este projeto é

Uma **pipe isolada de entrada de documentos**. Ela recebe um arquivo e devolve duas coisas:

- um **registro tipado**, com os campos extraídos num esquema fixo;
- um **laudo**, que diz o que a pipe encontrou no caminho: o que foi removido, o que não pôde ser lido, o que não fecha e em que ela não confia.

O consumidor decide o que fazer com o laudo. A pipe não decide por ele.

O primeiro tipo de documento é o **currículo**. A arquitetura não depende dele: trocar o tipo de documento troca o esquema e as regras de coerência, e não os estágios.

## O que este projeto não é

- **Não é um OCR novo.** Conversão e reconhecimento de texto já existem em ferramentas maduras. A pipe compõe o que existe e mede o resultado.
- **Não julga a pessoa.** Ela não classifica candidato, não dá nota e não recomenda. Em recrutamento, "triagem" costuma querer dizer isso, e por isso a palavra não é usada aqui.
- **Não verifica a verdade.** Sem uma fonte externa, a pipe não sabe se uma experiência existiu. Ela aponta o que é incoerente ou implausível dentro do próprio documento, como sinal para uma pessoa.
- **Não é antivírus.** Ela reduz a superfície de ataque do arquivo e isola quem o abre. Não promete detectar todo arquivo malicioso.
- **Não elimina a injeção de instrução.** Nenhuma defesa conhecida faz isso. A pipe limita o estrago por arquitetura e publica a taxa de ataque que passa, num conjunto de ataques declarado.

## Para quem

- **Consumidor direto:** o sistema que hoje recebe o arquivo e chama um modelo, como um sistema de recrutamento, um assistente com ferramentas ou uma fila de cadastro.
- **Leitor do resultado:** quem precisa decidir se confia em extração por modelo de linguagem e quer número medido, e não opinião.

## Termos

| Termo | Significado aqui |
|---|---|
| Ataque | Tentativa de fazer a pipe, ou quem consome a saída dela, agir fora do previsto |
| Portador | O lugar do arquivo onde o ataque está: texto oculto, metadado, imagem, anexo |
| Carga | O que o ataque quer que aconteça: mudar um campo, inserir uma instrução na saída, vazar dado, derrubar o conversor |
| Campo tipado | Campo com formato restrito: data, enumeração, número, texto curto com padrão |
| Campo de texto livre | Campo que aceita frase, como a descrição de uma experiência. É o canal que resta para uma instrução atravessar |
| Laudo | O relatório que acompanha o registro: veredito, motivos, sinais e origem de cada campo |
| Linha de base ingênua | O jeito comum de fazer: extrair o texto do arquivo, inclusive o que está em imagem, e entregá-lo inteiro ao modelo, pedindo um JSON |

## O que quer dizer "entrada limpa"

A expressão tem dois níveis, e o projeto mede os dois separados.

- **Limpa na estrutura.** A saída obedece ao esquema: nenhum campo a mais, nenhum tipo errado, nenhum conteúdo fora de campo. Isso se garante por construção e se verifica em toda execução.
- **Limpa no conteúdo.** Nenhum campo carrega texto que a pessoa não vê no documento renderizado, nem instrução dirigida a um modelo. Isso não se garante. Mede-se por taxa, contra um conjunto de ataques declarado, e o laudo marca o campo em que a pipe desconfia.

Uma afirmação de segurança deste projeto sempre diz de qual nível fala e contra qual conjunto de ataques.
