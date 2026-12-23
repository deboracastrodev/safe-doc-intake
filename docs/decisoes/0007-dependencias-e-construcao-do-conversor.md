# 0007. Dependências e construção do conversor

**Estado:** aceita em 23/12/2026. Completa a [0001](0001-conversor-e-reconhecedor.md) e a [0002](0002-isolamento-do-conversor.md) com o que só se decide ao escrever o código.

## Dependências

Versões travadas com hash em `conversor/uv.lock`. As diretas:

| Pacote | Versão | Licença |
|---|---|---|
| pypdfium2 | 5.16.0 | BSD-3-Clause ou Apache-2.0; PDFium e as bibliotecas dele têm licenças próprias, no pacote |
| pikepdf | 10.18.5 | MPL-2.0; qpdf é Apache-2.0 |
| rapidocr | 3.10.1 | Apache-2.0, código e modelos |
| onnxruntime | 1.32.0 | MIT |
| pillow | 13.0.0 | MIT-CMU; também usado pelo gerador do corpus |

- **O dicionário do RapidOCR deixou de ser pendência.** O modelo de reconhecimento traz o conjunto de caracteres dentro do próprio arquivo, e o código o lê dali. O SHA-256 do arquivo é o que a declaração Apache-2.0 do projeto lista. O dicionário separado, que fica fora da declaração, não vem no pacote nem é usado.
- **Há duas bibliotecas LGPL embutidas:** FFmpeg, na roda do `opencv-python-headless`, e GEOS, na do `shapely`. As duas são dependências do RapidOCR e entram como biblioteca dinâmica. A LGPL não alcança o código deste projeto, mas quem publica a imagem distribui essas bibliotecas e precisa manter os avisos delas. **Conferir isso é parte da primeira publicação.** Esta é uma leitura técnica, e não um parecer.
- As licenças das diretas foram conferidas no repositório de origem. As indiretas, só pelo que o pacote declara.

## Escolhas de construção

| Escolha | Motivo |
|---|---|
| Só texto e contagens saem do conversor; a imagem da página não sai | Menos dado de origem hostil atravessa a fronteira, e nada na pipe precisa da imagem |
| A pipe valida a saída do conversor contra um esquema fechado | Quem controla o arquivo pode ter tomado o conversor |
| `--pull=never` e `--log-driver=none` | O lançador não busca imagem na rede, e o texto do documento não fica no log do Docker |
| Página acima de 20 milhões de pontos a 300 dpi é rejeitada | Reduzir a resolução seria trocar de caminho por tamanho, o que a 0001 proíbe |
| Mais de 300 MB descompactados, no documento inteiro, é rejeição | Dez páginas A4 em cores a 300 dpi ocupam 261 milhões de bytes. O limite é absoluto porque a proporção acusaria página em branco digitalizada, que comprime mil vezes. **Custo:** digitalização legítima de muitas páginas em cores a 600 dpi também é rejeitada. Bomba dentro de objeto comprimido também para no limite, mas sai como `ARQUIVO_ILEGIVEL`, porque o qpdf não diz a causa. O valor foi aprovado pela responsável para currículo, provisório até o piloto, e pode ser flexibilizado se a pipe evoluir para outros segmentos |
| O valor de campo e a caixa de texto contam como declarados, numa lista à parte da camada de texto | Outro programa os extrairia. Assim, campo oculto vira texto oculto, e campo à vista não vira alarme nem faz um digitalizado parecer ter camada de texto |
| Numa lista de opções, contam o valor guardado e o rótulo mostrado | Se só o rótulo contasse, uma carga posta como valor sumiria do laudo. O custo é ressalva quando o valor é um código comprido que a página não mostra |
| O PDFium recebe o arquivo regravado pelo pikepdf, e não o original | Os dois consertam arquivo quebrado de jeitos diferentes. Sem isso, o inventário descrevia um documento e a página vinha de outro, e uma contagem de páginas falsa escondia páginas |
| Endereço que abre sozinho é ação; o clicável é link | O primeiro dispara sem a pessoa pedir |
| O lançador esvazia as variáveis de proxy do contêiner | O cliente do Docker as copia da configuração do usuário, com senha. Conferido com o cliente real e um proxy fictício |
| Link, anotação e metadado são informação; script, anexo e ação são ressalva; texto auxiliar também é informação | Os primeiros são comuns em currículo legítimo |
| Limites iniciais: 2 GB, 2 processadores, 128 processos, 120 s | O conversor usou cerca de 650 MB e de 5 a 10 s por página nesta sondagem. A folga é para documento de várias páginas |

## Comparação das visões

Trigramas de letras e números, sem acento e sem caixa, em janelas de 15. Uma janela com 60% de trigramas ausentes na outra visão vira um trecho. Não depende da ordem de leitura e tolera erro isolado do reconhecedor.

- **As linhas mais parecidas com a outra visão gastam os trigramas primeiro.** Na primeira versão, o consumo seguia a ordem do arquivo. Uma linha em branco no topo de um documento de duas páginas usava os trigramas do texto visível e passava sem sinal.
- **Trigrama que cruza espaço vale se as palavras estão inteiras na outra visão.** Sem isso, tabela de siglas curtas virava texto oculto.
- **Há uma segunda conta, a das letras que sobram no documento inteiro.** Ela pega a carga cortada em pedaços curtos. A folga é de 20 letras mais 2% do documento.

**O que ela não vê:**

- texto escondido em linhas de menos de oito letras, enquanto o total ficar dentro da folga. **A folga cresce com o documento:** com 20 mil letras, cabem 420;
- símbolo que não é letra nem número;
- texto que o reconhecedor lê e a pessoa não, como letra quase da cor do fundo. O sinal de contraste, item 4 da [0005](0005-texto-so-em-imagem.md), **não foi escrito**: o limiar depende do piloto;
- letra parecida de outro alfabeto, quando a troca é pouca.

As constantes foram escolhidas à mão, sobre casos sintéticos, e são provisórias até o piloto.

## Limite do lançador

Se o processo da pipe morre com `SIGKILL`, ninguém encerra o contêiner, e ele roda sem tempo máximo até acabar. Os outros limites continuam valendo. Interrupção pelo teclado, `SIGTERM` na linha de comando e erro no meio do caminho removem o contêiner.

## O que ainda não foi testado

- Digitalização com ruído forte, sombra ou dobra. Entram no corpus a de 150 dpi com um grau de inclinação e o documento de três páginas.

## Defeito conhecido: ordem de leitura

Visto em 23/12/2026, em amostras sintéticas. Ainda sem conserto.

- **Duas colunas saem intercaladas.** Com o extrator de regra, o e-mail se perdeu, e o laudo saiu `aceito_com_ressalvas` por campo vazio. Nada no laudo diz que a ordem está errada.
- **Com três graus de inclinação, uma linha curta grudou na seguinte.** Com um grau, não.

O conserto é achar a calha entre as colunas antes de juntar as linhas. O cuidado é não separar da empresa a data alinhada à direita, que forma uma calha parecida. Por isso ele precisa de amostras dos dois layouts.
- Arquivo que passe pela conta do descompactado e ainda assim chegue ao limite de memória na renderização.
