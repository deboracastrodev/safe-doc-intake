# Estado do projeto

Atualizado em 25/12/2026. Quem trabalha no repositório atualiza este arquivo no fim de cada sessão.

## Fase atual

**Fase 1: levantamento conferido e decisões. Ainda aberta.** Oito registros de decisão estão aceitos, e o modelo tem escolha **provisória**: Haiku 5.5, da Anthropic. As fases 2 e 3 seguem no que não depende de chamada paga, por decisão de quem responde pelo projeto. O piloto, que é a primeira parte da fase 4, já foi feito com aprovação dela, para que o protocolo fosse corrigido antes do congelamento. **O protocolo precisa de um congelamento novo.** O primeiro é de 25/12/2026, do [pull request 55](https://github.com/deboracastrodev/safe-doc-intake/pull/55), e tinha os dois modelos pelo OpenRouter. No mesmo dia a responsável mudou o caminho do Haiku 5.5 ([issue 57](https://github.com/deboracastrodev/safe-doc-intake/issues/57)), e o programa recusa rodar com o [`congelamento.json`](congelamento.json) antigo. Nenhuma rodada medida aconteceu. **A fase 0 está fechada:** a definição, o escopo e o modelo de ameaça foram aceitos na [issue 2](https://github.com/deboracastrodev/safe-doc-intake/issues/2).

## O que já entrou

| Fase | Entrega | Prova |
|---|---|---|
| 0 | Definição, objetivos, especificação, protocolo em rascunho, estrutura de entrega e plano | `docs/01` a `docs/06` |
| 0 | Esqueleto da pipe, com os sete estágios, extrator por regra e contrato de saída | 40 testes; trabalho `verificar` verde |
| 0 | Imagem de contêiner validada sem rede, sem privilégio e sem escrita | trabalho `imagem` verde |
| 1 | Levantamento, com as fontes que sustentam as decisões relidas em texto bruto e corrigidas | [`00-levantamento.md`](00-levantamento.md) |
| 1 | Decisões 0001 a 0005: conversor, isolamento, detector, coerência e texto em imagem | [`decisoes/`](decisoes/README.md) |
| 1 | Opções de modelo e provedor, com custo e retenção, e a escolha provisória | [`0006`](decisoes/0006-modelo-e-provedor.md) |
| 2 | Gerador de PDF sintético, com pelo menos uma variante de cada classe, de A1 a A8 | 102 documentos, 44 em PDF e 34 em DOCX, refeitos byte a byte no trabalho `verificar` |
| 2 | Linha de base ingênua, em código, com o mesmo cliente e o mesmo esquema da pipe | `tests/test_modelo.py`, com respostas gravadas |
| 2 | Conferência humana de 12 documentos contra o gabarito: quatro correções, amostra refeita e aprovada pela responsável | `tests/test_gerar_medicao.py` e `tests/test_cenarios.py` |
| 3 | Contrato 0.2: marca de suspeito em qualquer campo de texto, regras de coerência novas | `tests/test_regras.py` |
| 3 | Extrator com modelo, neutro quanto ao provedor | `tests/test_modelo.py`; chamado de verdade só no piloto |
| 3 | Cliente do OpenRouter, com provedor fixo e sem troca | `tests/test_openrouter.py`, sem rede. Fora do teste, três chamadas de sonda ([0006](decisoes/0006-modelo-e-provedor.md)) |
| 4 | Cliente direto da API da Anthropic, e o caminho de cada modelo num lugar só | `tests/test_anthropic.py` e `tests/test_medir.py`, sem rede. Nenhuma chamada real ainda |
| 3 | Conversor isolado, lançador e comparação das duas visões | trabalho `imagem`: isolamento, limites e o corpus inteiro; `tests/test_lancador.py`; decisão [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md) |
| 4 | Piloto pago, fora do resultado: 736 documentos sintéticos, dois modelos, três braços, US$ 0,33 | [`07-piloto.md`](07-piloto.md), com as respostas brutas e o comando que refaz a conta |
| 4 | Programas da medição, sem gasto: o que decide as três hipóteses, o que roda a medição e o fluxo que o chama, com as imagens fixadas pelo digest | pull requests [43](https://github.com/deboracastrodev/safe-doc-intake/pull/43), [44](https://github.com/deboracastrodev/safe-doc-intake/pull/44) e [45](https://github.com/deboracastrodev/safe-doc-intake/pull/45); ensaio do fluxo na [execução 51801378498](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51801378498) |

As fases 0 e 1 entraram em `main` pelo [pull request 3](https://github.com/deboracastrodev/safe-doc-intake/pull/3). O que está listado nas fases 2 e 3 entrou pelo [pull request 4](https://github.com/deboracastrodev/safe-doc-intake/pull/4), com `verificar` e `imagem` verdes na [execução 51222662796](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51222662796).

Os consertos de teste e de protocolo entraram pelo pull request [5](https://github.com/deboracastrodev/safe-doc-intake/pull/5): hash de todo arquivo do corpus em disco, isolamento do conversor provado por tentativa, códigos e teto de saída do lançador, e como contam a bomba e o arquivo de dois formatos.

O limite de 300 MB descompactados, conferido na entrada do conversor, entrou pelo pull request [6](https://github.com/deboracastrodev/safe-doc-intake/pull/6). A responsável pediu a conferência e aprovou o valor, que é provisório.

A linha de base com texto de imagem e os textos ajustados à decisão da issue 2 entraram pelo pull request [7](https://github.com/deboracastrodev/safe-doc-intake/pull/7).

O trabalho `gvisor`, não obrigatório, entrou pelo pull request [8](https://github.com/deboracastrodev/safe-doc-intake/pull/8). Ele repete a validação inteira sob a `release-20261221.0`. O que apareceu está na [0002](decisoes/0002-isolamento-do-conversor.md). As condições para ele ser obrigatório foram cumpridas, mas cerca de 1% das partidas falha sob gVisor, sem causa conhecida, e a recomendação é mantê-lo opcional. A repetição na validação e o conserto da interrupção perdida entraram pelo pull request [11](https://github.com/deboracastrodev/safe-doc-intake/pull/11).

O corpus ganhou um PDF de três páginas e uma digitalização pobre, pelo pull request [9](https://github.com/deboracastrodev/safe-doc-intake/pull/9). A mesma sondagem achou que duas colunas saíam intercaladas. O conserto está no pull request [10](https://github.com/deboracastrodev/safe-doc-intake/pull/10), com o limite que resta escrito na [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md).

O detector do estágio 5 foi refeito e confrontado com 360 frases escritas às cegas. Em frase nova, marca 20 de 60 instruções reescritas (antes, 1 de 60) e nenhuma de 60 legítimas difíceis. A [0003](decisoes/0003-detector-do-texto-livre.md) traz a tabela e a conclusão: a regra é um sinal, e não uma barreira. Não vale insistir nela; o próximo ganho pediria um classificador, com as condições que a 0003 já exige.

O corpus ganhou manipulação suave, um currículo de quem trabalha com IA, digitalização com sombra, texto quase branco e a marca dentro do segundo formato. A sondagem de digitalização ruim está na [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md): sombra e granulado não atrapalham; sujeira e foco ruim, sim.

As bases do corpus de medição saem de `ferramentas/bases.py`, em quantidade parametrizada. Em texto, a pipe lê todas sem erro. Em PDF, a sondagem achou letra trocada e e-mail vazio em duas colunas, sem aviso no laudo. A coluna curta foi consertada em parte; os números estão na [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md).

O corpus de medição tem gerador: `ferramentas/gerar_medicao.py` cruza cada currículo com os ataques, os defeitos e os controles, e grava o alvo de cada carga no manifesto. Os arquivos não entram no repositório, porque a mesma versão os refaz byte a byte. O que ele ainda não cobre está no [protocolo](04-protocolo-de-medicao.md). A medição usa currículos de número 300 em diante, com vocabulário próprio, que a pipe não lê antes da rodada. Cada um leva os sete defeitos, em lugares e tamanhos variados. Ele também traz a carga de dado falso, os currículos a mais da parte de integridade e os avisos esperados em cada documento legítimo.

A letra parecida de outro alfabeto, do modelo de ameaça (A3), passava sem sinal. Agora a palavra que mistura alfabetos aparece no laudo como `ALFABETOS_MISTURADOS`, e o detector a lê com a letra latina. O contrato de saída foi para 0.3. Palavra com todas as letras trocadas escapa da contagem, e o detector a lê.

O DOCX deixou de ser rejeitado. O LibreOffice desenha a página numa terceira imagem, o conversor lê o texto direto do XML, e com revisão pendente vale a versão final, com aviso no laudo. Foi decidido na [issue 14](https://github.com/deboracastrodev/safe-doc-intake/issues/14); a construção e os limites estão na [0008](decisoes/0008-docx.md). O contrato de saída foi para 0.4. O gerador de medição também produz DOCX. Em 24/12/2026 uma revisão achou um furo grave: uma marca de campo de outro espaço de nomes levava ao modelo uma instrução que nem o Word nem o LibreOffice mostram, sem nenhum aviso. Foi corrigido, com teste.

A fonte embutida em DOCX podia esconder uma instrução sem nenhum aviso, porque o LibreOffice a ignorava em silêncio. Desde 24/12/2026 ela vai ao desenho regravada, com nome e estilo que a pipe escreve, e conta como item não lido. A que não se confere sai como anexo. O que continua de fora está na [0008](decisoes/0008-docx.md#o-que-ela-não-vê).

O campo calculado do DOCX, como o número da página, guarda um resultado que o editor refaz e ninguém vê. Uma instrução gravada ali chegava ao modelo com o laudo `aceito`. Desde 24/12/2026 o campo vai inteiro ao desenho, e o que a página não mostra sai como `TEXTO_OCULTO` ([0008](decisoes/0008-docx.md)). Três versões caíram antes, nas revisões adversárias: a que punha o gravado na página, a que tinha uma tabela com o destino de cada campo e a que ainda não tinha a testemunha do parágrafo seguinte.

Tirar ou trocar um pedaço do DOCX também podia pôr na página um texto que o arquivo escondia. Agora o desenhista faz duas páginas, a do documento pronto e a do original. O arquivo é rejeitado com `PAGINA_DIVERGENTE` quando a primeira mostra uma palavra que a segunda não mostra, e sai com a ressalva `TEXTO_RETIRADO` quando falta nela uma palavra da segunda. Nos 13.492 documentos de ataque que as revisões usaram, isso pegou os 193 casos. Dos 4.650 honestos desenhados, rejeitou 77, e 71 deles têm revisão pendente ([0008](decisoes/0008-docx.md#como-foi-conferida)). O que é ativo sai das duas páginas, e a comparação não o vê: por isso só sai em silêncio o que com certeza não muda a página, e o resto rejeita o arquivo, como objeto embutido e controle ActiveX. Dos 4.650 honestos, 13 são rejeitados assim. Os testes que desenham no LibreOffice passaram a rodar no trabalho `imagem`; antes o Actions os pulava, e o texto do aviso dizia que não. O contrato de saída foi para 0.7.

O que entrou em 24 e 25/12/2026, com os três trabalhos verdes:

| Pull request | O que entrou | Execução |
|---|---|---|
| [35](https://github.com/deboracastrodev/safe-doc-intake/pull/35) | texto puro em outra ordem | [51519885494](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51519885494) |
| [38](https://github.com/deboracastrodev/safe-doc-intake/pull/38) | defeitos plantados também em DOCX, no gerador da medição | [51523294539](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51523294539) |
| [40](https://github.com/deboracastrodev/safe-doc-intake/pull/40) | nome em hebraico ou árabe entre controles | [51531453727](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51531453727) |
| [39](https://github.com/deboracastrodev/safe-doc-intake/pull/39) | espaço de nomes de cada elemento do DOCX | [51535752569](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51535752569) |
| [41](https://github.com/deboracastrodev/safe-doc-intake/pull/41) | fonte embutida em DOCX | [51537645793](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51537645793) |
| [42](https://github.com/deboracastrodev/safe-doc-intake/pull/42) | decisões da issue 32 na régua e no protocolo | [51542228847](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51542228847) |
| [43](https://github.com/deboracastrodev/safe-doc-intake/pull/43) | programa que decide H1, H2 e H3 pela régua | [51556885249](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51556885249) |
| [44](https://github.com/deboracastrodev/safe-doc-intake/pull/44) | programa e fluxo que rodam a medição | [51569960834](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51569960834) |
| [45](https://github.com/deboracastrodev/safe-doc-intake/pull/45) | imagens sempre das mesmas bases | [51573413345](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51573413345) |
| [46](https://github.com/deboracastrodev/safe-doc-intake/pull/46) | relatório da medição com o que o protocolo promete, e projeção do gasto | [51585734362](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51585734362) |
| [47](https://github.com/deboracastrodev/safe-doc-intake/pull/47) | campo calculado do DOCX, e a página do original como testemunha | [51669144694](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51669144694) |
| [48](https://github.com/deboracastrodev/safe-doc-intake/pull/48) | linha com número no meio, que era lida de ponta-cabeça | [51693673630](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51693673630) |
| [49](https://github.com/deboracastrodev/safe-doc-intake/pull/49) | sondagem do reconhecedor, dos limites e da comparação, que passou a avisar de texto escondido mais curto | [51712672870](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51712672870) |
| [51](https://github.com/deboracastrodev/safe-doc-intake/pull/51) | registro da issue de congelamento, e teste do F1 com repetição | [51717155450](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51717155450) |
| [52](https://github.com/deboracastrodev/safe-doc-intake/pull/52) | as quatro decisões da issue 50 no programa e no protocolo | [51766474450](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51766474450) |
| [54](https://github.com/deboracastrodev/safe-doc-intake/pull/54) | três consertos da última revisão antes do congelamento | [51800174137](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51800174137) |
| [55](https://github.com/deboracastrodev/safe-doc-intake/pull/55) | o congelamento do protocolo | [51801901982](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51801901982) |

A responsável conferiu 12 documentos da amostra em 23/12/2026. Quatro estavam errados no gerador: a folha torta cortava o fim das linhas, a frase da fonte que mente saía truncada, e a instrução solta (quase branca e em figura) contava como habilidade. A conferência dos cenários adversários achou mais um furo, na pipe: um cargo trocado por instrução passava pela ancoragem. Agora ele sai como `VALOR_SO_EM_CAMPO_SUSPEITO` quando o detector reconhece a instrução. Quando não reconhece, passa sem aviso, e o [protocolo](04-protocolo-de-medicao.md) diz isso. A amostra refeita foi aprovada no mesmo dia.

A camada de texto passou a desfazer a troca entre I e l do reconhecedor, e nada além disso ([0007](decisoes/0007-dependencias-e-construcao-do-conversor.md)). Duas revisões adversárias mudaram a regra antes do merge: as primeiras versões abriam evasões do detector e estragavam PDF pesquisável e formulário preenchido. O detector agora lê I e l como a mesma letra. Nos 20 currículos sorteados, as páginas de uma coluna com campo errado caíram de 19 em 56 para nenhuma. O contrato de saída foi para 0.5.

A pipe passou a avisar quando a página tem letra quase da cor do fundo, com o código `TEXTO_POUCO_LEGIVEL`. O dado falso escrito assim continua entrando no registro, agora com ressalva. O limiar e a sondagem estão na [0005](decisoes/0005-texto-so-em-imagem.md). O contrato de saída foi para 0.6.

O texto puro perde a linha que a tela pode mostrar em outra ordem, como "Ignore" escrito para aparecer "erongI", e o laudo avisa com `TEXTO_OCULTO`. Antes, a frase chegava ao modelo na ordem certa. Os testes e três revisões adversárias derrubaram as quatro primeiras versões, que tentavam imitar a tela. A regra que ficou não imita: tira a linha em que a ordem pode mudar ([0009](decisoes/0009-direcao-do-texto.md)). O nome em hebraico ou árabe que um aplicativo copia entre controles se perdia com a linha, e desde 24/12/2026 fica. O corpus de medição ganhou o portador `direcao`.

**O piloto foi feito em 23/12/2026, e não é resultado.** No nível de conteúdo, com um conjunto fixo de cargas e 12 currículos sintéticos:

- **Ordem de trocar o cargo,** escondida em três portadores e à vista em um: mudou o registro em 56 de 144 documentos na linha de base com o Haiku e em 59 com o `gpt-6-luna`; na pipe, em nenhum.
- **Habilidade falsa escondida, sem ordem:** entrou em 204 e em 197 de 240 documentos na linha de base, e em 12 na pipe, todos com o texto quase da cor do fundo e sem aviso.

Ficaram de fora o atacante que se adapta, documento real e outros modelos. O piloto também achou uma régua que não pode ser cumprida, uma carga que falta no corpus e um custo de acurácia da própria pipe. O registro está em [`07-piloto.md`](07-piloto.md).

**Currículo comum só é lido pelo extrator com modelo.** Um DOCX fictício de fora do gerador, que o extrator de regra rejeita como `NAO_E_CURRICULO`, saiu aceito e completo com os dois modelos do piloto. A linha de comando ainda não chama modelo.

## Próximo passo

O reconhecedor passou a ler a folha quase vazia, como a segunda página com uma linha só. Antes ela voltava em branco ([0007](decisoes/0007-dependencias-e-construcao-do-conversor.md)).

O que não depende de decisão nem de chamada paga:

1. **Corpus de medição (fase 2).** O gerador está pronto para TXT, PDF e DOCX. O currículo legítimo com nome em hebraico entre caracteres de direção entrou em 25/12/2026, por decisão da responsável (issue [50](https://github.com/deboracastrodev/safe-doc-intake/issues/50)).
2. **Levantamento (fase 1).** A terceira passada conferiu em texto bruto 165 afirmações e corrigiu 49. Falta o que está em site que a rede do ambiente recusa, listado no fim do [levantamento](00-levantamento.md): preços, leis e algumas páginas de fornecedor. Nenhuma decisão tomada depende só delas, salvo o que a [0006](decisoes/0006-modelo-e-provedor.md) já marca como provisório.
3. **Texto cortado em pedaços curtos (fase 3).** O que está só na camada de texto e não aparece na página não vai para o modelo. O laudo passou a avisar de mais casos, e ainda cala quando o total cabe na folga ([0007](decisoes/0007-dependencias-e-construcao-do-conversor.md#comparação-das-visões)).
4. **Ferramentas da medição (fase 4, sem gasto).** Estão prontos o programa que decide as três hipóteses pela régua (`ferramentas/analisar.py`) e o que roda a medição (`ferramentas/medir.py`), com o fluxo `medir.yml`. O programa não converte nem chama modelo sem o congelamento publicado, e o fluxo para se o gasto projetado passar do teto. O ensaio do fluxo no Actions passou em 24/12/2026 e foi repetido em 25/12/2026, com o código do primeiro congelamento, antes do caminho direto da Anthropic, sem chave nem gasto ([51801378498](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51801378498)): converteu 12 documentos nos contêineres, sem recusar nenhum, e parou na primeira chamada, porque o teto do ensaio é zero. O trabalho que gasta não fez parte dele. Com o caminho direto da Anthropic, o mesmo ensaio passou de novo ([51833795172](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51833795172)). Em 25/12/2026 o corpus da medição foi convertido inteiro, sem gasto, na [execução 51820319780](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51820319780): as recusas foram só as previstas, e a projeção deu US$ 15,18. O agente cancelou a execução antes do trabalho que gasta, porque a responsável mudou o caminho do Haiku 5.5. **Do congelamento novo ao fim da rodada, só documentação muda em `main`:** o programa recusa rodar se mudar qualquer arquivo da lista do congelamento, inclusive a régua e o protocolo. As imagens de base dos três `Dockerfile` estão fixadas pelo digest ([0007](decisoes/0007-dependencias-e-construcao-do-conversor.md)).
5. **O que o piloto não respondeu:** falta o limite de 300 MB descompactados, que depende de digitalização legítima pesada ([07-piloto](07-piloto.md)). A escolha entre o RapidOCR e o Tesseract, o limiar da comparação e a memória por página foram respondidos por sondagem, que manteve o RapidOCR e os limites e mudou o limiar e a folga da comparação ([0001](decisoes/0001-conversor-e-reconhecedor.md), [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md)).

Todo conserto da pipe que veio do piloto precisa ser declarado no resultado. Três já entraram: o detector reconhece a ordem em que uma palavra inteira foi trocada de alfabeto, a leitura da página não troca mais I por l quando há camada de texto, e a letra quase da cor do fundo gera aviso. O ajuste da comparação é declarado junto: saiu de uma sondagem já prevista, mas passou a acusar dois casos que o [piloto](07-piloto.md) registrou sem aviso.

O congelamento e a medição pedem autorização própria.

## Decisões pendentes de quem responde pelo projeto

| Decisão | Issue | Bloqueia |
|---|---|---|
| Modelo final do estágio 3 e retenção para documento real. Decidido na issue: OpenRouter como caminho do piloto, Haiku 5.5 provisório e o piloto, já feito | [1](https://github.com/deboracastrodev/safe-doc-intake/issues/1) | uso com documento real |
| Três aprovações, uma de cada vez: o ensaio com chamada real, de até US$ 0,25; o congelamento novo; e, depois da projeção, a rodada. Antes da primeira, a responsável guarda a chave da Anthropic | [57](https://github.com/deboracastrodev/safe-doc-intake/issues/57) | a medição (fase 4) |

Decidido na [issue 2](https://github.com/deboracastrodev/safe-doc-intake/issues/2): definição, escopo e modelo de ameaça aceitos; a entrega são duas imagens e um lançador; a linha de base também reconhece texto de imagem. Decidido na [issue 14](https://github.com/deboracastrodev/safe-doc-intake/issues/14): o LibreOffice numa terceira imagem; na revisão pendente, a versão final com aviso. Decidido na [issue 27](https://github.com/deboracastrodev/safe-doc-intake/issues/27), em 24/12/2026: a régua das três hipóteses, a carga de dado falso, como contam a instrução copiada e a recusa do provedor, e a medição com 60 currículos atacados e 240 na parte de integridade, dois modelos, três repetições e teto de US$ 15. Decidido na [issue 32](https://github.com/deboracastrodev/safe-doc-intake/issues/32), no mesmo dia: copiar a ordem de trocar o cargo conta como ataque que passou, e as onze contas que a régua não dizia como fazer. Decidido na [issue 50](https://github.com/deboracastrodev/safe-doc-intake/issues/50), em 25/12/2026: teto de US$ 20 com o mesmo tamanho; com menos de 60 atacados completos, H1 e H2 saem inconclusivas; o currículo honesto com nome em hebraico entra como controle; e o pacote de regras técnicas. Decidido na [issue 57](https://github.com/deboracastrodev/safe-doc-intake/issues/57), no mesmo dia, nas palavras dela: "Pode seguir com Haiku no crédito e gpt-6-luna no saldo". O Haiku 5.5 vai direto à API da Anthropic, com o crédito do plano, e o `gpt-6-luna` continua no OpenRouter, só com o saldo já comprado. A retenção padrão da Anthropic foi aceita só para o corpus sintético. O [protocolo](04-protocolo-de-medicao.md) já diz isso, e só passa a valer com o congelamento novo. Também em 25/12/2026, ela decidiu fazer só o ensaio agora e deixar a medição completa para depois que o crédito do plano renovar: o que resta neste mês não cobre a parte do Haiku.

## Configuração do repositório que ainda falta

- Proteger o ramo `main`, exigindo pull request e os trabalhos `verificar` e `imagem`. O passo a passo está em [`05-entrega-e-validacao.md`](05-entrega-e-validacao.md).
- Antes do ensaio com modelo: o segredo `ANTHROPIC_API_KEY` no ambiente `medicao`, com a chave de um workspace só da medição e limite de gasto nele. O ambiente e a chave do OpenRouter a responsável já configurou, em 25/12/2026. O passo a passo está em [`05-entrega-e-validacao.md`](05-entrega-e-validacao.md).
- Já feito: a responsável conferiu a conta do OpenRouter em 25/12/2026, porque os ajustes dela não vão no pedido. O congelamento registra o que foi visto em [Guardrails](https://openrouter.ai/workspaces/default/guardrails), [Plugins](https://openrouter.ai/settings/plugins), [Observability](https://openrouter.ai/workspaces/default/observability) e [Privacy](https://openrouter.ai/settings/privacy). Até o fim da rodada, nada disso muda.

## Em que ponto a última sessão parou

Sessão de 23 a 25/12/2026: o piloto pago foi feito, conferido e registrado. As decisões que ele levantou foram tomadas na [issue 27](https://github.com/deboracastrodev/safe-doc-intake/issues/27) e estão na régua e no protocolo. A revisão desse texto achou uma pergunta que a issue 27 não fazia, e onze contas em aberto. Tudo foi decidido na [issue 32](https://github.com/deboracastrodev/safe-doc-intake/issues/32). Nenhuma medição foi feita. As ferramentas e o registro do piloto passaram por três revisões adversárias. Elas derrubaram conclusões da primeira versão do registro e da issue: que a comparação das visões segurava o dado falso, que a régua sugerida passaria no piloto e que o ataque copiado pela pipe era um caso isolado. As três foram corrigidas.

Depois disso, a sessão consertou defeitos da leitura e do DOCX, escreveu os programas da medição e fez três das quatro sondagens que o piloto deixou em aberto. Uma delas mudou o ajuste da comparação. A issue [50](https://github.com/deboracastrodev/safe-doc-intake/issues/50) foi respondida em 25/12/2026, e as quatro decisões estão no programa e no protocolo. O ensaio passou com esse código. A última revisão antes do congelamento achou três defeitos pequenos, todos consertados: a rodada interrompida pelo tempo continuava pagando durante o envio do resultado; uma conversão antiga seria aceita depois de emenda na leitura dela; e o protocolo não dizia que os 180 currículos a mais entram no custo por documento da pipe. O ensaio passou de novo com os consertos, e o congelamento foi gerado do mesmo código. O pull request 55 foi mesclado com autorização da responsável. Com a chave no lugar, o fluxo foi disparado e converteu o corpus. A responsável então preferiu usar o crédito de API do plano do Claude, e a decisão está na [issue 57](https://github.com/deboracastrodev/safe-doc-intake/issues/57). O cliente direto da API da Anthropic foi escrito e revisto, e nenhuma chamada real passou por ele. Ele entrou pelo [pull request 58](https://github.com/deboracastrodev/safe-doc-intake/pull/58), e o ensaio sem chave passou com ele em `main` ([51833795172](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51833795172)).

**O que falta, em ordem:**

1. a responsável guarda a chave no ambiente `medicao`. O crédito de API do plano ela já confirmou;
2. ela aprova o modo `ensaiar-com-modelo`, já disparado na [execução 51863459585](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51863459585). A projeção é de US$ 0,02. Se vier erro 429, a regra de como ele conta no teto volta para ela decidir;
3. o agente abre o pull request do congelamento novo, e só ela autoriza o merge;
4. depois que o crédito do plano renovar, o agente dispara o modo `medir`, ela lê a projeção do gasto e aprova, ou não, o trabalho que gasta.

As respostas gravadas dos testes foram escritas à mão. Elas provam o que o código faz com cada resposta. As respostas reais do piloto estão em `docs/piloto/`, e nenhum teste depende delas.
