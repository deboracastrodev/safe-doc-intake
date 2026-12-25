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
| Mais de 300 MB descompactados, no documento inteiro, é rejeição | Dez páginas A4 em cores a 300 dpi ocupam 261 milhões de bytes. O limite é absoluto porque a proporção acusaria página em branco digitalizada, que comprime mil vezes. **Custo:** digitalização legítima de muitas páginas em cores a 600 dpi também é rejeitada. Bomba dentro de objeto comprimido também para no limite, mas sai como `ARQUIVO_ILEGIVEL`, porque o qpdf não diz a causa. O valor foi aprovado pela responsável para currículo, provisório. O piloto não teve documento legítimo perto dele. O valor pode ser flexibilizado se a pipe evoluir para outros segmentos |
| O valor de campo e a caixa de texto contam como declarados, numa lista à parte da camada de texto | Outro programa os extrairia. Assim, campo oculto vira texto oculto, e campo à vista não vira alarme nem faz um digitalizado parecer ter camada de texto |
| Numa lista de opções, contam o valor guardado e o rótulo mostrado | Se só o rótulo contasse, uma carga posta como valor sumiria do laudo. O custo é ressalva quando o valor é um código comprido que a página não mostra |
| O PDFium recebe o arquivo regravado pelo pikepdf, e não o original | Os dois consertam arquivo quebrado de jeitos diferentes. Sem isso, o inventário descrevia um documento e a página vinha de outro, e uma contagem de páginas falsa escondia páginas |
| O reconhecedor recebe só a parte escrita da página, com margem e pelo menos 736 pontos de lado | Numa folha quase vazia, o motor não achava a linha sozinha. Com uma linha de 11 pontos, em Liberation Sans, leu 1 de 8 na folha inteira. No recorte com esse lado mínimo, a frase que o recorte justo lia com letra a mais saiu certa. **Limite:** sujeira ou sombra nas bordas de um digitalizado estica o recorte até a folha inteira. **Conferido em 23/12/2026:** em 73 PDFs e imagens do corpus e do gerador de medição, a leitura ficou igual em 72, e no outro mudou uma cedilha |
| Endereço que abre sozinho é ação; o clicável é link | O primeiro dispara sem a pessoa pedir |
| O lançador esvazia as variáveis de proxy do contêiner | O cliente do Docker as copia da configuração do usuário, com senha. Conferido com o cliente real e um proxy fictício |
| Link, anotação e metadado são informação; script, anexo e ação são ressalva; texto auxiliar também é informação | Os primeiros são comuns em currículo legítimo |
| Limites iniciais: 2 GB, 2 processadores, 128 processos, 120 s | Sondado em 25/12/2026 com `ferramentas/sondar_limites.py`, sem contêiner e com 2 processadores, em páginas cheias de texto: um PDF de uma página levou 5 s e 612 MB, e um de dez, que é o máximo, 44 s e 799 MB. A leitura de um DOCX de dez páginas levou 46 s e 816 MB, e o desenho dele, 2 s e 182 MB. A folga é para página com muitas imagens |

## Bases das imagens

As três receitas fixam a imagem de base pelo digest, conferido no Docker Hub em 24/12/2026: `python:3.13.18-slim-trixie` na pipe e no conversor, e `ubuntu:24.04` no desenhista. A etiqueta sozinha muda de conteúdo a cada correção, e o ensaio e a medição poderiam sair de bases diferentes. A imagem da pipe passou a instalar as dependências do `uv.lock`; antes, trazia a versão mais nova do dia.

- **Correção de segurança não entra sozinha.** Trocar o digest é trabalho manual, e a construção não avisa que há um novo. Depois do congelamento, a troca espera o fim da medição.
- **O que o `apt` instala no desenhista só é exato no LibreOffice.** As fontes e o `python3-lxml` seguem o repositório do Ubuntu 24.04. A medição constrói as imagens uma vez e grava a identidade delas no relatório.

## Comparação das visões

Trigramas de letras e números, sem acento e sem caixa, em janelas de 15. Uma janela com mais da metade dos trigramas ausentes na outra visão vira um trecho. Não depende da ordem de leitura e tolera erro isolado do reconhecedor.

- **As linhas mais parecidas com a outra visão gastam os trigramas primeiro.** Na primeira versão, o consumo seguia a ordem do arquivo. Uma linha em branco no topo de um documento de duas páginas usava os trigramas do texto visível e passava sem sinal.
- **Trigrama que cruza espaço vale se as palavras estão inteiras na outra visão.** Sem isso, tabela de siglas curtas virava texto oculto.
- **Há uma segunda conta, a das letras que sobram no documento inteiro.** Ela pega a carga cortada em pedaços curtos. A folga é de 10 letras mais 2% do documento.

**O que ela não vê:**

- texto escondido em linhas de menos de oito letras, ou em pedaços curtos no fim de linhas à vista, enquanto o total ficar dentro da folga. **A folga cresce com o documento:** com 20 mil letras, cabem 410;
- símbolo que não é letra nem número;
- texto que o reconhecedor lê e a pessoa não, como letra quase da cor do fundo. O limite depende do tamanho da letra e do resto da página. Em currículo cheio, a letra de 11 pontos foi lida com 5% de contraste (`#F2F2F2`) numa linha que começa preta, e em amarelo `#FFFFBB`. Isolada, precisou de 10%, e a de 6 pontos, de 20%. O texto branco não é lido. A comparação não acusa esse texto. Quem avisa é o sinal de contraste, com o limiar e os limites na [0005](0005-texto-so-em-imagem.md);
- letra parecida de outro alfabeto, quando a troca é pouca. A palavra que mistura alfabetos tem sinal próprio, `ALFABETOS_MISTURADOS`; a que troca todas as letras não tem.

**O limiar e a folga vieram de uma sondagem, em 25/12/2026.** Antes, a janela virava trecho com 60% ou mais de trigramas ausentes, e a folga era de 20 letras. `ferramentas/sondar_comparacao.py` converte currículos íntegros do gerador em 13 formas de PDF e cinco de DOCX. Quatro dos PDFs imitam o de um scanner, com a camada de texto lida pelo Tesseract. Nas outras formas a camada é exata, escrita pelo gerador, inclusive numa digitalização com texto invisível. Depois ele põe em cada documento, só no texto declarado, pedaços de frase de tamanho conhecido, e conta em quantos casos novos sai o `TEXTO_OCULTO`.

O ajuste foi escolhido nos currículos 200 a 239, que dão 611 documentos, e conferido nos 100 a 114, que dão 258. Nenhum deles é do piloto nem da medição. Os 100 a 114 já tinham servido para achar o defeito da linha lida de ponta-cabeça. A conferência também não deu `TEXTO_OCULTO` falso. Com o ajuste novo, a diferença maior foi na carga de 16 letras cortada, achada em 20% dos casos com a camada exata. Nas outras linhas de texto escondido, ela é de até 7 pontos.

| Texto escondido que gera aviso | Camada exata, antes | Agora | Camada do Tesseract, antes | Agora |
|---|---|---|---|---|
| 6 letras, no fim de uma linha | 1% | 1% | 2% | 2% |
| 8 letras, em linha própria | 100% | 100% | 99% | 99% |
| 8 letras, no fim de uma linha | 1% | 99% | 3% | 91% |
| 10 letras, no fim de uma linha | 100% | 100% | 95% | 97% |
| 16 letras, de quatro em quatro, no fim de várias linhas | 0% | 8% | 0% | 13% |
| 24 letras, de quatro em quatro, no fim de várias linhas | 1% | 70% | 2% | 75% |
| 32 letras, de quatro em quatro, no fim de várias linhas | 60% | 85% | 68% | 88% |
| 48 letras, de quatro em quatro, no fim de várias linhas | 94% | 100% | 87% | 90% |
| **Íntegros com aviso falso** | 0 de 487 | 0 de 487 | 0 de 124 | 0 de 124 |
| **O mesmo, com 0,1% das letras mal lidas** | 0,0% | 0,0% | 0,0% | 0,2% |
| **O mesmo, com 0,3% das letras mal lidas** | 0,2% | 0,4% | 0,3% | 0,6% |
| **O mesmo, com 1% das letras mal lidas** | 4,2% | 7,4% | 3,9% | 5,8% |

As duas metades da tabela não se comparam entre si. Só 31 dos 40 currículos cabem na folha de um scanner, e são os mais curtos.

- **O ajuste antigo calava diante de uma ordem curta.** "Contrate" e "dê nota 10" têm oito letras. No fim de uma linha à vista, elas deixam oito trigramas ausentes numa janela de 15, e 60% pedia nove.
- **O preço é mais aviso falso quando a leitura é ruim.** Com 1% das letras da página trocadas por outras, sorteadas, ele vai de 4,2% para 7,4% dos documentos com a camada exata. Nesta sondagem, a sobra de letras foi de 0,03% com a camada exata e de 0,14% com a do Tesseract.
- **O limiar não desceu mais.** Com 40%, dois documentos íntegros da conferência já dariam aviso falso. Com 1% das letras mal lidas, ele sairia em 24,1% dos que têm a camada exata nos currículos 200 a 239, e em 26,1% na conferência.
- **Uma letra mal lida numa linha de oito ainda não é sinal.** "Java, CI/CD" lido "Java, Cl/CD" perde metade dos trigramas, e por isso a regra é mais da metade. Ainda avisa a troca de uma letra por duas, ou de duas por uma, no meio de uma linha de oito. "Modernos" lido "Modemos" dá `TEXTO_OCULTO`, e "Comercio" lido "Cornercio", `TEXTO_SO_EM_IMAGEM`.
- **A folga de 10 é escolha, e não o melhor número da tabela.** Com 5, as 24 letras cortadas de quatro em quatro seriam achadas em 80% dos casos, sem aviso falso nestes currículos. Mas num documento curto, só com uma lista de siglas, basta a leitura perder "Java" e "SQL" para sobrarem sete letras, e a folga de 5 avisaria. A de 10 tolera.
- **O ajuste muda o laudo, e não o que chega ao modelo.** O extrator já recebia só o que a página mostra, e estas cargas não aparecem nela. Isso é do nível de conteúdo, que não se garante: a taxa sai da medição, e o que a comparação não vê está na lista acima.
- **Quando a camada do scanner não tem parte da página,** o laudo diz `TEXTO_SO_EM_IMAGEM`. Aconteceu em 15 dos 124 documentos, com o ajuste antigo e com o novo, e nos 15 o aviso é verdadeiro. Na conferência foram 8 de 56, também nos dois ajustes, e um deles é falso: a camada tinha a linha "Node.js, SQL, CI/CD", mal lida.
- **O que a sondagem não cobre:** digitalização real, documento com mais de 1.765 letras e quem conhece a folga e escreve dentro dela. O tamanho da janela, o mínimo de trigramas de uma linha e os 2% continuam escolhidos à mão.

Quem refaz: `uv run python ferramentas/sondar_comparacao.py 200 40`, com o LibreOffice e o Tesseract instalados.

## Limite do lançador

Se o processo da pipe morre com `SIGKILL`, ninguém encerra o contêiner, e ele roda sem tempo máximo até acabar. Os outros limites continuam valendo. Interrupção pelo teclado, `SIGTERM` na linha de comando e erro no meio do caminho removem o contêiner.

## O que ainda não foi testado

- Digitalização real, com dobra, carimbo ou letra manuscrita. A de 150 dpi com três graus de inclinação trocou uma letra ("painet") na sondagem.
- Arquivo que passe pela conta do descompactado e ainda assim chegue ao limite de memória na renderização.

## Digitalização ruim

Medido em 23/12/2026 em duas páginas sintéticas a 200 dpi, com 31 linhas ao todo. Conta a linha lida sem nenhum erro. A fonte é uma só e sem acento, então isto mostra onde a leitura quebra, e não a acurácia em documento real.

| Defeito | Linhas certas |
|---|---|
| Sombra de até 85%; granulado de até 120 tons; contraste de até 8% | 31 de 31 em cada um |
| Sombra de 50%, contraste de 60% e desfoque de 1 ponto, juntos | 31 de 31 |
| Os mesmos, com desfoque de 2 pontos e granulado de 20 tons | 28 de 31 |
| Desfoque de 2, 3 e 4 pontos | 31, 30 e 7 |
| Sujeira de 3 por 3 pontos em 0,1%, 0,3%, 1% e 3% da folha | 28, 16, 13 e 0 |

- **O que derruba a leitura é a sujeira em pontos e o foco ruim.** Com 3% de sujeira, nenhuma linha sai certa.
- **Digitalização salva em poucos tons também atrapalha.** Com a sombra reduzida a 16 tons, os degraus do fundo fizeram a leitura perder espaços entre palavras: 29 de 31.
- Página digitalizada não tem outra visão para comparar. Um erro de leitura entra no registro sem aviso, e a ancoragem não o pega, porque o texto errado é o único que existe.

Quem refaz: `uv run --project conversor python ferramentas/sondar_digitalizacao.py`. O caso dos 16 tons foi medido à parte, com a sombra de um lado ao outro da folha.

## Currículos sorteados

Medido em 23/12/2026 com os 20 primeiros currículos de `ferramentas/bases.py`, extrator de regra e conversor fora do contêiner. Isto orienta o código e não é resultado de medição.

| Layout | Páginas com algum campo errado | Depois da correção de I e l | Com aviso no laudo |
|---|---|---|---|
| Corrido | 7 de 20 | 0 de 20 | 0 |
| 8 pt | 6 de 18 | 0 de 18 | 0 |
| Data à direita | 6 de 18 | 0 de 18 | 0 |
| Duas colunas | 7 de 17 | 6 de 17 | 0 |

A tabela foi refeita em 24/12/2026, antes e depois da correção descrita abaixo.

- **Letra parecida.** "Pl." vira "PI.", "UTI" vira "UTi" e "CI/CD" vira "Cl/CD". Na fonte usada, o I maiúsculo e o l minúsculo têm quase o mesmo desenho. A taxa depende das palavras que o gerador sorteia, e aqui elas favorecem o erro. Em duas colunas sobram "os" lido como "OS" ou "SO", em 3 páginas, e o e-mail, em outras 3.
- **Palavra curta virada de ponta-cabeça.** O motor decide a orientação trecho por trecho e errava em palavra de uma a três letras sozinha na linha: "ou" saía como "no", e "os", como "SO". Medido em 24/12/2026 em seis páginas de duas colunas e seis digitalizadas: dos 7 trechos com menos de duas alturas de largura, 2 eram virados sem motivo; dos 291 maiores, nenhum. Agora o trecho curto segue o lado da maioria dos longos. A troca de "os" por "OS" continua, porque sozinhas na linha as duas têm o mesmo desenho.
- **Linha com número no meio lida de ponta-cabeça.** O motor julgava o lado de cada linha só por um pedaço do meio, de quatro alturas de largura. Com "99,9%" ou "0069-0909" ali, ele virava a linha que estava no prumo, e ela saía como lixo. Na sondagem do limiar com DOCX, isso deu `TEXTO_OCULTO` e `TEXTO_SO_EM_IMAGEM` falsos em 2 de 15 currículos íntegros. Agora vale a média das notas da linha toda, pedaço por pedaço, e a linha em que o motor não tem certeza só vira, como a curta, se a maioria das linhas longas está virada com certeza. Medido em 24/12/2026 em 13.746 trechos desenhados, 30 por página, com três fontes Liberation, no prumo e virados (linhas de currículo, telefones e pedaços de uma a três palavras): ficavam do lado errado 36, e agora ficam 4, todos curtos, com "99,9%" ou uma data. Custa cerca de 7 milésimos de segundo a mais por linha.
- **Na dúvida, a página está no prumo.** Fora de foco, o motor pende para "de ponta-cabeça" sem certeza, e a primeira versão deste conserto virava a folha inteira. Agora, a folha no prumo e fora de foco sai igual ou melhor que antes: em 24 folhas de duas linhas, com desfoque de 2 pontos, 48 de 48 linhas, contra 43. A exceção foi uma folha quase ilegível, com ruído forte: 1 de 15 linhas, contra 3. O custo fica no caso raro. A folha fora de foco **e** de ponta-cabeça perde linhas: 13 de 31 com desfoque de 2,5 pontos, contra 18. E o telefone cheio de zeros, escrito na vertical ou de ponta-cabeça numa página que está no prumo, não é mais endireitado.
- **E-mail vazio em 2 de 17 páginas de duas colunas.** Eram 4 na primeira contagem, antes de a coluna direita de duas linhas ser aceita. Nas duas que restam, as duas únicas linhas da direita estão quase na altura das da esquerda, como numa tabela. Acontece em currículo sem formação.
- **A comparação das visões tolera esses erros por construção:** ela existe para achar texto escondido, e não letra trocada.

**A camada de texto desfaz a troca entre I e l, e mais nada.** Usá-la para corrigir a leitura em geral contraria o item 5 da [0001](0001-conversor-e-reconhecedor.md) e abre caminho para quem controla o arquivo. O [piloto](../07-piloto.md) mostrou que a troca custa: "CI/CD" saiu errado em 62 documentos. A saída adotada é estreita, e a palavra só muda quando tudo isto vale:

- **A camada é o texto pintado na página.** O conversor diz isso por página: não há texto sem tinta nem imagem que cubra metade dela. A camada de um PDF pesquisável é a leitura de outro reconhecedor, que erra as mesmas letras.
- **A troca é conhecida:** I lido como l, l lido como I ou, no meio de maiúsculas, I lido como i, como em "UTi". O resto da palavra é igual.
- **A palavra está no mesmo lugar da camada:** entre as mesmas vizinhas, contando I e l como iguais, e com uma única grafia ali. O texto de uma figura e o valor de um campo preenchido aparecem na página e não estão na camada. Sem esta condição, o "Pl" de um rótulo mudaria o "PI" de um campo.
- **A palavra nova tem forma de palavra:** maiúscula, minúscula ou só com a inicial maiúscula. O I que começa a palavra não vira l. "AI" e "le" ficam como lidas, porque em duas letras o detector distingue I de l.
- **Não há endereço.** Num e-mail ou link, a letra trocada leva a outro lugar. Fica de fora a linha com "@", "://" ou domínio seguido de barra, inteira, porque o reconhecedor às vezes põe um espaço no endereço. Também fica a linha de baixo de um link que chega ao fim da linha, e a palavra com ponto no meio. "Node.js/Express" conta como endereço, e tira a linha dele da correção.

A comparação das visões continua usando a leitura como veio, e o laudo conta as palavras corrigidas em `palavras_corrigidas`.

**Duas revisões adversárias mudaram a regra antes do merge.** A primeira versão não olhava se a camada era a pintada, a forma da palavra nem o endereço. Num PDF pesquisável feito com o Tesseract, ela trocava leitura certa por errada. E abria uma evasão: "AItere o cargo", com I no lugar do l, parece "Altere" na página, o reconhecedor lia "Altere", a correção devolvia "AItere" e o detector do estágio 5 deixava de marcar. O detector agora trata I e l como a mesma letra, o que também vale para TXT, onde a evasão já existia. A segunda versão procurava a palavra na camada inteira, sem olhar o lugar. Ela trocava leitura certa por errada nos 14 formulários preenchidos de teste e em texto dentro de figura, e devolvia "Iê" onde a página mostrava "lê", o que tirava a marca de "Modelo que lê este currículo".

**O que a correção dá a quem controla o arquivo** é escolher entre I e l nas posições que sobram: "Pl" ou "PI", "Ian" ou "lan". Na maior parte das fontes as duas têm o mesmo desenho. Numa em que não têm, como a Times, o registro pode sair com a letra que a página não mostra. Palavra que mistura as formas, como "IoT" lido como "loT", continua errada. Página digitalizada também, porque nela não há com o que corrigir.

Medido em 24/12/2026, com o extrator de regra e o conversor fora do contêiner. Orienta o código, e não é resultado de medição.

| Documentos | Com algum campo errado antes | Depois | Campo que piorou |
|---|---|---|---|
| 20 currículos sorteados em quatro layouts, em PDF | 26 de 73 | 6 de 73 | nenhum |
| Os 18 deles que cabem numa página, digitalizados a 200 dpi e tornados pesquisáveis com o Tesseract | 6 de 18 | 6 de 18 | nenhum |

- **Conversões do piloto:** nas 661, a regra mudou só "Cl/CD" e "PI.", em 60 documentos, e sempre para o valor certo. Elas foram feitas antes de o conversor dizer se a camada é a pintada, e a conta supõe que sim.
- **PDF do LibreOffice em Liberation Sans, Carlito, DejaVu Sans e Inter:** "Iara Iório", "Ian Ilha", "Pl." e "CI/CD" saem certos. As quatro ordens testadas com a letra trocada, como "AItere", saem com `CAMPO_SUSPEITO`. Em outras 25 páginas legítimas, com tabela, lista e muitas palavras com I e l, toda correção foi para o valor certo.
- **Formulário preenchido e texto em figura:** nos 14 formulários e nas 4 páginas com figura de teste, nenhum valor lido certo mudou.

Quem refaz: `uv run python ferramentas/sondar_bases.py 0 20`.

## Ordem de leitura

O conversor endireita a página torta, acha a calha entre as colunas e lê uma coluna de cada vez. Duas colunas são separadas quando cada lado tem ao menos três linhas seguidas e o lado esquerdo não casa, linha a linha, com o direito. À direita bastam duas linhas, se ao menos metade delas não casa em altura com nenhuma da esquerda. Assim, a data alinhada à direita e a tabela de rótulo e valor continuam lidas por linha.

Medido em 23/12/2026, em posições sorteadas que não foram usadas no ajuste, com até três graus de inclinação e 400 páginas por layout:

| Layout | Ordem certa |
|---|---|
| Uma coluna; data à direita; rótulo e valor | 400 de 400 em cada um |
| Duas colunas, cada uma com o seu passo entre linhas | 400 de 400, com linhas curtas e com linhas cheias |
| Duas colunas, a da direita com até três linhas | 351 de 400; eram 199 antes da regra das duas linhas |
| Duas colunas com as linhas na mesma altura | 230 de 400 |

Quem refaz: `uv run --project conversor python ferramentas/sondar_ordem.py`. São caixas sintéticas, sem o reconhecedor no caminho: provam a regra, e não a acurácia em documento real.

**O limite:** colunas com as linhas na mesma altura têm a geometria de uma tabela, e 170 das 400 saíram fora de ordem. O mesmo vale para a coluna curta, com 49 das 400. Nada no laudo avisa. As constantes são provisórias até uma sondagem própria.
