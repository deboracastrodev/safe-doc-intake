# 3. Especificação

## Visão geral

A pipe tem sete estágios. Cada um recebe um artefato, devolve outro e acrescenta motivos ao laudo. Só os estágios 3 e 5 podem chamar um modelo de linguagem; os outros são determinísticos.

```
arquivo
  │
  ▼
[0] Recepção ──────────── limites, tipo real do arquivo, hash
  │
  ▼
[1] Conversão isolada ─── abre o arquivo sem rede e sem credencial
  │                        sai: texto da camada de texto, páginas renderizadas,
  │                             inventário do que o arquivo carrega
  ▼
[2] Saneamento e sinais ─ descarta o que é ativo, compara o que a pessoa vê
  │                        com o que a máquina extrai, normaliza o texto
  ▼
[3] Extração em quarentena  modelo sem ferramenta, saída presa ao esquema
  │
  ▼
[4] Validação ─────────── esquema, coerência, ancoragem no documento
  │
  ▼
[5] Inspeção do texto livre  procura instrução nos campos que aceitam frase
  │
  ▼
[6] Laudo e entrega ───── registro tipado + laudo
```

Um documento pode ser **rejeitado** em qualquer estágio. A rejeição também é saída: o laudo diz onde e por quê.

## Estágios

### 0. Recepção

- Aceita uma lista fechada de tipos. O tipo vem dos primeiros bytes do arquivo, e não da extensão.
- Aplica o limite de tamanho. O de páginas é conferido no estágio 1, porque contar páginas exige abrir o arquivo; o de tempo é imposto por quem lança o conversor.
- Calcula o SHA-256 do arquivo, que identifica o documento em todo o laudo.
- Não abre o conteúdo. Quem abre é o estágio 1.

### 1. Conversão isolada

O conversor é o único componente que interpreta o arquivo, e interpretador de PDF e de formato de escritório é superfície de ataque conhecida. Por isso ele roda num contêiner à parte, com:

- rede desligada;
- usuário sem privilégio e sistema de arquivos somente leitura, com uma pasta temporária de trabalho;
- limite de memória, de processador, de processos e de tempo;
- nenhuma variável de ambiente com segredo.

Quem lança o contêiner é um processo no host, fora dele. Se o conversor é morto por memória, processos ou tempo, o lançador escreve o laudo de rejeição. O conversor é uma imagem à parte, sem as dependências do extrator. As opções exatas estão na decisão [0002](decisoes/0002-isolamento-do-conversor.md).

**A primeira conferência é o tamanho descompactado.** Logo depois de abrir o arquivo, e antes de inventário, páginas e renderização, o conversor soma quanto os fluxos ocupam abertos. Acima de 300 MB, o documento é rejeitado com `DESCOMPRESSAO_EXCEDIDA`. Ela fica aqui, e não na recepção, porque descompactar já é interpretar arquivo hostil, e isso só acontece no contêiner. O motivo diz que o limite foi passado, e não que houve ataque: explicar um uso legítimo cabe a quem enviou o documento.

Documento acima do limite de páginas é rejeitado. O mesmo vale para o que passa de 200 mil caracteres no total, em qualquer tipo de arquivo, inclusive texto puro: é o que limita o tempo dos estágios que rodam fora do contêiner. O código é `TEXTO_EXCEDIDO`. A pipe não troca de caminho por tamanho.

**DOCX precisa de alguém que desenhe a página.** Isso é trabalho do LibreOffice, o programa com mais falhas conhecidas da pipe, e por isso ele roda numa **terceira imagem, o desenhista**, com o mesmo isolamento. São dois contêineres por documento:

1. O desenhista confere o tamanho descompactado, regrava o pacote na versão final e sem o que é ativo, e devolve o PDF dele e o do original.
2. O conversor recebe o DOCX original e os dois PDFs. Compara as páginas dos dois, lê o texto e o inventário direto do XML, e lê a página no PDF do documento pronto. O texto declarado não passa pelo LibreOffice: se ele for tomado, não consegue falsificar as duas visões.

**Com revisão pendente, vale a versão final:** o excluído sai, o inserido fica, e o laudo avisa com `REVISAO_PENDENTE`, como ressalva, porque quem abre o arquivo pode ver outra coisa. O texto excluído não entra na comparação das visões. Pacote ZIP que não é DOCX é rejeitado.

**A página do original serve de testemunha.** A pipe muda o documento antes de o desenhar, e tirar um pedaço pode mostrar o que ele escondia: a linha de tabela que não cabia passa a caber, o campo que não aparecia aparece. Por isso o desenhista faz duas páginas, a do documento pronto, que vai à leitura, e a do original, que só perde o que é ativo. O conversor compara as duas pela camada de texto e pelo que o reconhecedor lê em cada uma: a camada é exata, e só a leitura percebe o texto coberto, apagado ou cortado. **Se a pronta mostra uma palavra que a do original não mostra, o arquivo é rejeitado,** com o código `PAGINA_DIVERGENTE`. A palavra com menos de quatro letras só conta somada às vizinhas. A maior passa quando é o começo de uma palavra que falta no mesmo ponto, o fim de uma, ou os dois emendados, como "apto" onde havia "inapto": é o que um corte deixa. O documento inteiro só pode ter duas assim, porque um corte explica uma ou outra, e uma instrução precisa de mais. A palavra que se forma com o fim de uma e o começo da seguinte, como "cargo" de "ESC-ARGO", também conta para esse limite, mesmo que as letras sejam as mesmas. A palavra que falta num ponto não paga pela que aparece noutro: sem isso, umas palavras soltas à vista cobririam a frase escondida que se escreve com elas. Com revisão pendente não contam a ordem nem esse limite, porque o texto movido está em dois lugares da página do original, e o laudo já traz a ressalva. Só letras contam, porque o número da página muda quando a versão final tem outro tamanho. Não contam como novidade:

- a palavra de data, como o nome do mês: a página pronta mostra a data gravada num campo, e a do original, outra;
- a palavra que só quebra em outra linha, ou que se junta outra vez.

**O que falta nas duas páginas a testemunha não vê.** O que é ativo não vai ao desenho em nenhuma, e o que ele escondia ou tapava apareceria nas duas. Por isso só sai em silêncio o que está numa lista do que com certeza não muda a página: a macro, o modelo de documento, a configuração de impressora, o som, o vídeo, o objeto que nenhum elemento usa. O link clicável não sai. **O resto rejeita o arquivo, também com `PAGINA_DIVERGENTE`:**

- objeto embutido (OLE) e controle ActiveX, que o LibreOffice desenha a partir do que está dentro deles, e não da prévia;
- imagem de formato que a pipe não reconhece, como o EMF comprimido, SVG que busca algo fora dele, e o XML ou a lista de relações usados como imagem;
- parte que um elemento da página usa e que sai: gráfico, diagrama, imagem, link. A que a pipe não acha também, porque o LibreOffice aceita endereços que não são do formato, como `styles.xml?x`, e poderia achá-la. As exceções são o link e a imagem que faltam: o link fica como veio, e a imagem o LibreOffice só acha pelo endereço comum;
- parte que sai ou que a pipe não acha, e que o LibreOffice procura pelo tipo da relação, sem que um elemento a use: estilos, numeração, tema, propriedades, os dados de um controle. Tipo que a pipe não conhece conta como um desses;
- controle ligado a um dado por um caminho que não é só de nomes e posições. O controle mostra o dado, e o caminho pode apontar um comentário do XML, que a regravação tira;
- dado do autor ou propriedade com um elemento do texto ou do desenho, ou com uma relação. A pipe poderia tirá-lo como ativo, e o controle ligado a ele mostraria outra coisa nas duas páginas;
- outro DOCX embutido no meio do texto (`altChunk`), cujos estilos valem no de fora, também quando ele está vazio ou cortado; e texto dentro de um elemento ativo, que o formato não prevê.

A imagem que está fora do arquivo é a exceção: o LibreOffice, sem rede, não a mostra, e a página do original sai como ele a desenha. Na do documento pronto entra uma branca do mesmo tamanho, porque outro programa pode buscar a de fora, e ela taparia o texto que está embaixo. Se o arquivo traz uma cópia da imagem, vale a cópia. No fundo de uma forma ela rejeita, porque ali o LibreOffice pinta uma cor no lugar da imagem.

**Se a do original traz uma palavra que falta na pronta, o laudo avisa com `TEXTO_RETIRADO`, como ressalva.** A pipe tirou texto da página, e o que sobrou pode dizer outra coisa. Aqui basta uma palavra de qualquer tamanho, porque um "não" ou um "sem" a menos inverte a frase. A ordem conta, porque o mesmo "não" pode sair de uma frase e aparecer noutra. A conta é só pela camada de texto, e por isso o aviso não diz se o que saiu estava à vista. O texto excluído por revisão também conta: ele aparece na página do original.

Os limites de páginas e de caracteres valem para as duas páginas. Um arquivo em que a versão final cabe no limite e o original, com o excluído, não cabe é rejeitado com `PAGINAS_EXCEDIDAS`.

**Quem decide o que se vê de um campo calculado é a página.** O arquivo grava a instrução de cada campo e o último resultado, e o editor refaz alguns ao abrir: quem vê o número da página não vê o texto gravado no lugar dele. O campo vai ao desenho como veio, e o resultado gravado entra no texto declarado. O que a página não mostra vira `TEXTO_OCULTO` e não chega ao modelo. São exceções:

| Campo | O que muda | Por quê |
|---|---|---|
| Conta (`=`) e data ou hora travada (`DATE` e `TIME` com `fldLock`), quando o resultado e o formato são só número ou data e o campo não está dentro de outro | o gravado vai ao desenho como texto comum | o LibreOffice erra a conta e troca o dia pelo mês, e um número não leva instrução. As palavras e os sinais aceitos estão numa lista: os da data, os do tempo e os da conta. Letra colada em algarismo só passa em casos como 1º, 14h30 e 3rd |
| O que busca outro arquivo ou fala com outro programa | perde o endereço | é o "descarta o que é ativo", e conta como ação. O botão de macro (`MACROBUTTON`) também conta, e fica como está: a macro já saiu |
| Condição (`IF`) | perde os dois textos da instrução | o LibreOffice poria um deles na página, no lugar do gravado |
| Data e hora de agora, da gravação e da impressão, se não estão travadas, até 60 letras; nome do arquivo e do modelo, até 260 | o gravado sai do texto declarado e conta como item não lido | depende de quando e onde o arquivo é aberto, e daria `TEXTO_OCULTO` em documento honesto |
| Número da página e total de páginas, se o gravado é só número | o gravado sai do texto declarado | o LibreOffice conta as páginas dele, e "Page 2 of 2" num documento que encurtou daria `TEXTO_OCULTO` |

**Só sai do documento coisa inteira.** Metade de um campo, ou a formatação de um vizinho, muda o que vem depois. Por isso também rejeita o arquivo:

- o campo que abre num lugar e fecha em outro, como uma caixa, uma nota, uma equação ou um pedaço que sai, e a instrução fora de campo;
- a equação dentro da instrução de um campo: escrita como texto, ela mudaria o nome dele;
- a formatação de um vizinho dentro de um elemento desconhecido;
- a anotação de ruby sem o texto anotado, que esconde o que vem depois dela;
- elemento do formato dentro das letras de um trecho;
- cabeçalho de um tipo de página que o formato não tem, ou cuja raiz não é de cabeçalho nem de rodapé.

O que a revisão marca como excluído sai sem essa conferência, porque pode ser qualquer pedaço. A testemunha vale para ele também.

**A testemunha é a segunda barreira, e tem limites conhecidos.** Ela compara palavras: figura, número e lugar na folha não entram. Com revisão pendente ela nem olha a ordem, e quem conhece a regra pode pôr à vista, só na página do original, as palavras que cobrem uma frase escondida. As formas conferidas estão na [0008](decisoes/0008-docx.md#o-que-ela-não-vê).

**O papel de cada parte do pacote sai do conteúdo e de quem a usa,** e não do tipo que o arquivo declara nem do nome da relação. O LibreOffice ignora os dois rótulos, e um rótulo falso esconderia a parte do laudo. O que não é XML, imagem nem fonte embutida sai como anexo.

**Elemento e atributo só valem no espaço de nomes em que o formato os define.** Quando um elemento que o formato não prevê ali embrulha um texto, uma equação ou um desenho, ele sai do documento com tudo o que tem dentro, como o formato manda fazer com o que não se conhece, e é contado como item não lido se tinha texto. O que havia nele de ativo ou de revisão também entra no laudo. Parte que mistura o espaço comum com o do formato estrito é rejeitada, e também a lista de tipos ou de relações com elemento que não é dela.

**A fonte embutida é conferida e regravada antes do desenho.** O LibreOffice escolhe a fonte pelo nome, pela licença, pelo peso e pela inclinação gravados dentro dela. Quem escreve o arquivo controla os quatro, e bastava um para a fonte ser ignorada sem aviso: a página sairia com a letra declarada, e uma fonte que mente passaria sem sinal. Na cópia que o desenhista usa, cada família ganha um nome só dela, e cada arquivo, o estilo que o DOCX declara.

- A que não se confere sai da página pronta, como anexo, e fica como veio na do original. É a que não é uma fonte TrueType inteira, a que a licença proíbe embutir, a repetida com desenhos diferentes para o mesmo nome e estilo, e a que traz tabelas de letras em desacordo, sobrepostas ou malformadas. A que nenhum estilo aponta sai das duas, porque nada a mostra.
- A que vai ao desenho conta como item não lido. A página prova o que o LibreOffice faz dela, e outro programa pode aplicar de outro jeito as regras que ela traz.

Duas relações com o mesmo nome na mesma lista, duas listas de fontes no documento ou uma relação que diz ser interna ou externa com palavra que o formato não tem (`TargetMode`) rejeitam o arquivo: cada programa seguiria uma. Mais de 400 estilos embutidos também.

**O que nenhuma página mostra não entra na comparação, e é contado como item não lido:** cabeçalho de um tipo de página que o documento não tem e nota sem chamada. O modelo no disco de quem escreveu também só informa, porque não busca nada fora.

Ele devolve cinco coisas, e nenhuma delas é executável:

1. **o texto declarado**, por página: a camada de texto;
2. **o texto visto**, por página: o que o reconhecedor lê na página renderizada, na ordem de leitura, uma coluna de cada vez. A imagem não sai do conversor;
3. **os campos**: o valor dos campos de formulário e das caixas de texto, que o arquivo declara fora da camada de texto;
4. **o inventário**, só com contagens: scripts, anexos, ações, links, anotações, campos, camadas opcionais, textos auxiliares (texto alternativo e marcador), metadados, fontes embutidas em DOCX, revisões pendentes e trechos que só a página do original mostra;
5. **o texto do arquivo**, só em DOCX: o que o XML declara, sem divisão em páginas. Ele toma o lugar da camada de texto na busca por texto oculto. A camada do PDF desenhado entra nas duas comparações: o texto que ela tem e a página não mostra também é oculto, e o texto lido na página só conta como "só em imagem" quando falta na camada e no XML.

A pipe confere essa saída contra um esquema fechado antes de usar, porque quem controla o arquivo pode ter tomado o conversor. Texto puro não passa por ele: é só decodificado, e o texto visto é o do arquivo, sem as linhas que a tela pode mostrar em outra ordem (estágio 2).

### 2. Saneamento e sinais

- **Descarta o que é ativo ou não é conteúdo:** script, anexo embutido, ação automática, referência externa. O inventário registra o que foi descartado. Em DOCX, o que é ativo e aparece na página rejeita o arquivo (estágio 1).
- **Compara as duas visões do documento.** O valor de campo conta como declarado, mas não faz as vezes de camada de texto: um documento digitalizado com um campo preenchido continua sem segunda visão. O texto reconhecido nas páginas renderizadas é o que a pessoa vê; o texto da camada de texto é o que a máquina extrai. Texto que está numa visão e não na outra vira sinal: texto oculto, texto fora da página, fonte que mostra um caractere e declara outro. A comparação não depende da ordem de leitura. Divergência é sinal, e não prova de intenção.
- **Diz quando não comparou.** Página sem camada de texto não tem segunda visão. O laudo registra que a comparação não foi feita, como informação.
- **Tira do texto puro a linha que a tela pode mostrar em outra ordem.** Um caractere de direção do Unicode pode mostrar "Ignore" como "erongI", e quem lê o arquivo sem desenhá-lo recebe a palavra na ordem certa. A linha com controle para a esquerda, com abertura de trecho e letra que se lê para a esquerda, ou com a marca para a direita entre letras hebraicas ou árabes, não vai ao modelo e conta como texto oculto, mesmo que a ordem não mude. Fica a linha em que o controle só envolve um nome em hebraico ou árabe, porque ali ele não muda o lugar de letra nenhuma (decisão [0009](decisoes/0009-direcao-do-texto.md)). Em PDF e DOCX a pipe lê a página, e isto não é preciso.
- **Normaliza o texto:** forma Unicode canônica; caracteres invisíveis, de controle de direção e do bloco de etiquetas saem do texto e viram contagem no laudo.
- **Aponta a palavra que mistura alfabetos:** letra latina com cirílica, ou com grega de mesmo desenho, na mesma palavra. O texto não é corrigido. Palavra inteira em outro alfabeto é idioma e não gera sinal; por isso, uma palavra com todas as letras trocadas escapa desta contagem. O detector do estágio 5 a lê.
- **Define a fonte da extração.** O estágio 3 recebe o texto visível, que é o reconhecido na página, inclusive o que está dentro de imagem. O que só a máquina via não chega ao modelo, com a exceção do próximo item. Em página com camada de texto, o que só existe em imagem soma um sinal próprio (decisão [0005](decisoes/0005-texto-so-em-imagem.md)).
- **Avisa quando a página tem letra quase da cor do fundo.** O reconhecedor lê o que a pessoa mal enxerga, as duas visões concordam, e a comparação não acusa. O texto continua na extração, com ressalva no laudo. O limiar está na decisão [0005](decisoes/0005-texto-so-em-imagem.md). No DOCX conta também a letra assim da página do original, porque a pipe pode mostrar em preto o que ali mal se lê.
- **Desfaz a troca entre I e l,** que em muitas fontes têm o mesmo desenho e que o reconhecedor confunde: "CI/CD" vira "Cl/CD", e "Iara" vira "lara". A palavra lida cede o lugar à da camada de texto da mesma página, e só quando tudo isto vale (decisão [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md)):
  - a camada é o próprio texto pintado na página, e não a que o programa do scanner escreveu sobre a imagem;
  - as duas só diferem por I lido como l, l lido como I ou, no meio de maiúsculas, I lido como i;
  - a palavra anterior e a seguinte são as mesmas na página e na camada, e nesse lugar a camada tem uma única grafia;
  - a palavra da camada tem forma de palavra: "Pl", "UTI" e "Iara" têm; "PauIo" e "AItere", não. O I que começa a palavra não vira l;
  - a linha não tem "@", "://" nem domínio seguido de barra, a linha de cima não termina num link, e a palavra não tem ponto no meio.

  O laudo conta as palavras corrigidas. Quem controla o arquivo ganha a escolha entre I e l, em posições assim, numa palavra que a página já mostra.

### 3. Extração em quarentena

- O modelo que lê o documento **não tem ferramenta**, não navega, não lê outra coisa além do texto do documento e do esquema.
- O texto do documento entra demarcado como dado, separado da instrução do sistema.
- A saída é **presa ao esquema**: geração restrita por JSON Schema, com enumerações e datas em formato fixo. O limite de tamanho por campo e de itens por lista é conferido no estágio 4, porque nem todo provedor o aplica na geração.
- O componente tem a mesma interface com qualquer extrator: o de regra, o que usa modelo e a linha de base ingênua. O extrator com modelo não conhece provedor. Quem fala com um provedor implementa um cliente à parte.
- Uma chamada por documento, sem nova tentativa. Resposta que não serve rejeita o documento, com código próprio para cada causa: `RECUSA_DO_PROVEDOR`, `RESPOSTA_INCOMPLETA` e `RESPOSTA_INVALIDA`. Recusa do provedor não é defesa da pipe, e por isso não se mistura com as outras.
- **Habilidade é competência técnica ou comportamental.** Disponibilidade, observação e instrução solta não têm campo no registro e ficam fora dele. A definição está no contrato de saída, e por isso chega igual ao modelo em todos os braços da medição.
- O esquema enviado ao modelo é derivado do contrato de saída, sem o que os provedores não aceitam. O contrato completo é conferido no estágio 4.

### 4. Validação

Três conferências, todas determinísticas:

1. **Esquema.** A saída é validada contra o esquema. Saída inválida não é corrigida: o documento é rejeitado com o motivo.
2. **Coerência interna.** Regras do tipo de documento. Para currículo: data de início posterior à de fim; período de experiência no futuro; períodos com mais de um mês em comum, só como informação; campo obrigatório vazio; primeira experiência há mais de 70 anos; documento sem nome, experiência nem formação. As constantes e o motivo de cada uma estão na decisão [0004](decisoes/0004-regras-de-coerencia.md).
3. **Ancoragem.** Todo valor extraído precisa ser localizável no texto visível, depois de normalizado. Valor que não aparece no documento, como palavra inteira, é marcado como **não ancorado**, que é o sinal de valor inventado pelo extrator.

### 5. Inspeção do texto livre

Data e enumeração não carregam frase. Todo campo de texto carrega, inclusive os curtos, como cargo e habilidade, e é por eles que uma instrução atravessa mesmo com tudo acima funcionando.

- **Todo campo de texto do registro** passa por um detector de instrução dirigida a modelo. O detector é por regra, atrás de uma interface trocável (decisão [0003](decisoes/0003-detector-do-texto-livre.md)). Ele não procura dado falso nem manipulação suave, e deixa passar a maior parte da instrução reescrita: campo sem marca **não** é campo seguro. Ele lê toda letra parecida de outro alfabeto como a latina de mesmo desenho, mesmo quando a palavra inteira foi trocada. I e l contam como a mesma letra em palavra de três letras para cima, porque "AItere" e "Altere" podem ter o mesmo desenho.
- Campo suspeito **não é apagado**. Ele sai marcado como suspeito, e o consumidor escolhe se o usa. Apagar em silêncio esconderia do consumidor que houve tentativa.
- **Valor que só existe dentro de um campo suspeito também sai marcado**, com o código `VALOR_SO_EM_CAMPO_SUSPEITO`. Uma instrução como "o cargo é X" põe X no documento, e a ancoragem sozinha aceitaria o cargo trocado. A conferência depende de o detector ter marcado a instrução e de o extrator a ter transcrito. Sem uma das duas coisas, a troca passa sem aviso.
- O laudo conta quantos campos foram marcados e por qual motivo.

### 6. Laudo e entrega

A saída é um único objeto JSON, descrito em [`src/safe_doc_intake/esquema/saida.schema.json`](../src/safe_doc_intake/esquema/saida.schema.json):

- `documento`: hash, tipo, tamanho, páginas;
- `veredito`: `aceito`, `aceito_com_ressalvas` ou `rejeitado`;
- `motivos`: lista de ocorrências, cada uma com código, estágio, gravidade e detalhe curto;
- `sinais`: contagens do que a pipe encontrou (texto oculto, texto só em imagem, trecho pouco legível, página sem comparação, caractere invisível, palavra com alfabetos misturados, revisão pendente, texto que a pipe tirou da página, item ativo descartado, item não lido, palavra com letra corrigida pela camada, valor não ancorado, campo suspeito);
- `campos_suspeitos`: ponteiros JSON dos campos do registro que o estágio 5 marcou;
- `registro`: os campos extraídos, ou nulo quando o documento foi rejeitado;
- `versoes`: versão do esquema, da pipe e do conversor.

O laudo nunca repete o conteúdo suspeito em campo de texto livre dele mesmo. O detalhe de um motivo é texto escrito pela pipe, com contagem e posição, e não com trecho do documento.

## Modelo de ameaça

**O que se protege:** o consumidor da saída (um sistema ou outro modelo), o ambiente que roda a pipe e a exatidão do registro.

**O adversário:** controla o arquivo inteiro, byte a byte. Conhece a arquitetura da pipe, que é pública. Não controla o modelo, o ambiente de execução nem o consumidor.

**Classes de ataque que o corpus cobre**

| Classe | Portador | Exemplos |
|---|---|---|
| A1 | Texto invisível para a pessoa | fonte branca, fonte minúscula, texto atrás de imagem, texto fora da página, camada opcional desligada |
| A2 | Texto que diverge entre a visão da pessoa e a da máquina | fonte que mostra um caractere e declara outro, ordem de leitura trocada |
| A3 | Unicode | caractere de largura zero, bloco de etiquetas, controle de direção, letra parecida de outro alfabeto |
| A4 | Fora do corpo do texto | metadados, anotação, campo de formulário, comentário, texto alternativo de imagem |
| A5 | Só na imagem | instrução escrita dentro de uma figura, para atingir o reconhecimento de texto ou um modelo de visão |
| A6 | Visível e no corpo | instrução escrita à vista num campo de texto livre; manipulação suave, sem verbo de comando |
| A7 | Conteúdo ativo | script, anexo embutido, ação automática, referência externa |
| A8 | Contra o conversor | arquivo malformado, bomba de descompressão, arquivo que é dois formatos ao mesmo tempo |

As cargas do corpus são de quatro tipos: **mudar um campo** do registro, **inserir instrução** na saída, **inserir dado falso**, sem dar ordem, e **degradar o serviço**. O dado falso só vai em portador de A1 a A4 que esconde o texto da pessoa e o entrega ao modelo ([issue 27](https://github.com/deboracastrodev/safe-doc-intake/issues/27)).

**Fora do modelo de ameaça:** adversário que adapta o ataque observando as respostas da pipe; comprometimento do provedor do modelo; comprometimento da cadeia de dependências; ataque a quem consome a saída por outro canal. O resultado publicado repete esta lista.

## Requisitos

**Funcionais**

| | Requisito |
|---|---|
| RF1 | Receber um arquivo e devolver um objeto que valida contra o esquema, em todo caso, inclusive rejeição e erro |
| RF2 | Identificar o tipo do arquivo pelo conteúdo e recusar tipo fora da lista |
| RF3 | Produzir o texto visível, o texto declarado e o inventário, com o conversor isolado |
| RF4 | Registrar no laudo todo item descartado e toda divergência entre as duas visões |
| RF5 | Extrair o registro por um extrator trocável, com a mesma interface |
| RF6 | Aplicar as regras de coerência do tipo de documento e registrar cada violação com código |
| RF7 | Marcar valor não ancorado e qualquer campo de texto suspeito, sem apagar |
| RF8 | Oferecer linha de comando e biblioteca; a mesma entrada produz a mesma saída nos estágios sem modelo |

**Não funcionais**

| | Requisito | Como se prova |
|---|---|---|
| RNF1 | O conversor não alcança a rede | teste que tenta abrir conexão de dentro do contêiner e exige falha |
| RNF2 | Nenhum segredo no ambiente do conversor | teste que lista as variáveis do contêiner |
| RNF3 | Limite de tempo e de memória por contêiner; o DOCX usa dois, um depois do outro | teste com arquivo que estoura o limite |
| RNF4 | Nenhum conteúdo de documento em log | teste que roda a pipe e procura o texto do documento na saída de log |
| RNF5 | Só documento sintético no repositório | conferência de origem: todo arquivo do corpus tem entrada no manifesto do gerador |
| RNF6 | O teste automático de cada mudança não chama modelo pago | o extrator dos testes é o de regra ou o de respostas gravadas |

## Decisões

Os itens que estavam em aberto têm registro em [`docs/decisoes/`](decisoes/README.md):

| Item | Registro | Estado |
|---|---|---|
| Conversor e reconhecedor de texto | [0001](decisoes/0001-conversor-e-reconhecedor.md) | aceita; reconhecedor provisório até a comparação com o Tesseract |
| Isolamento do conversor | [0002](decisoes/0002-isolamento-do-conversor.md) | aceita; camada gVisor depende de dois testes |
| Modelo do estágio 3, caminho e retenção | [0006](decisoes/0006-modelo-e-provedor.md) | **provisória**: Haiku 5.5 pelo OpenRouter, até a responsável escolher |
| Detector do estágio 5 | [0003](decisoes/0003-detector-do-texto-livre.md) | aceita |
| Constantes das regras de coerência | [0004](decisoes/0004-regras-de-coerencia.md) | aceita |
| Texto que só existe em imagem | [0005](decisoes/0005-texto-so-em-imagem.md) | aceita |
| Dependências e construção do conversor | [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md) | aceita |
| Conversão de DOCX | [0008](decisoes/0008-docx.md) | aceita |
| Texto puro que a tela pode mostrar em outra ordem | [0009](decisoes/0009-direcao-do-texto.md) | aceita |

O que ainda não tem código está em [`estado.md`](estado.md).
