# Estado do projeto

Atualizado em 23/12/2026. Quem trabalha no repositório atualiza este arquivo no fim de cada sessão.

## Fase atual

**Fase 1: levantamento conferido e decisões. Ainda aberta.** Sete registros de decisão estão aceitos, e o modelo tem escolha **provisória**: Haiku 5.5, da Anthropic. O resultado valerá para um modelo só, e a comparação entre provedores fica em aberto. As fases 2 e 3 seguem no que não depende de chamada paga, por decisão de quem responde pelo projeto. **A fase 0 está fechada:** a definição, o escopo e o modelo de ameaça foram aceitos na [issue 2](https://github.com/deboracastrodev/safe-doc-intake/issues/2).

## O que já entrou

| Fase | Entrega | Prova |
|---|---|---|
| 0 | Definição, objetivos, especificação, protocolo em rascunho, estrutura de entrega e plano | `docs/01` a `docs/06` |
| 0 | Esqueleto da pipe, com os sete estágios, extrator por regra e contrato de saída | 40 testes; trabalho `verificar` verde |
| 0 | Imagem de contêiner validada sem rede, sem privilégio e sem escrita | trabalho `imagem` verde |
| 1 | Levantamento, com as fontes que sustentam as decisões relidas em texto bruto e corrigidas | [`00-levantamento.md`](00-levantamento.md) |
| 1 | Decisões 0001 a 0005: conversor, isolamento, detector, coerência e texto em imagem | [`decisoes/`](decisoes/README.md) |
| 1 | Opções de modelo e provedor, com custo e retenção, e a escolha provisória | [`0006`](decisoes/0006-modelo-e-provedor.md) |
| 2 | Gerador de PDF sintético, com pelo menos uma variante de cada classe, de A1 a A8 | 92 documentos, 41 em PDF e 28 em DOCX, refeitos byte a byte no trabalho `verificar` |
| 2 | Linha de base ingênua, em código, com o mesmo cliente e o mesmo esquema da pipe | `tests/test_modelo.py`, com respostas gravadas |
| 2 | Conferência humana de 12 documentos contra o gabarito: quatro correções, amostra refeita e aprovada pela responsável | `tests/test_gerar_medicao.py` e `tests/test_cenarios.py` |
| 3 | Contrato 0.2: marca de suspeito em qualquer campo de texto, regras de coerência novas | `tests/test_regras.py` |
| 3 | Extrator com modelo, neutro quanto ao provedor | `tests/test_modelo.py`; **nenhum modelo foi chamado** |
| 3 | Cliente do OpenRouter, com provedor fixo e sem troca | `tests/test_openrouter.py`, sem rede. Fora do teste, três chamadas de sonda ([0006](decisoes/0006-modelo-e-provedor.md)) |
| 3 | Conversor isolado, lançador e comparação das duas visões | trabalho `imagem`: isolamento, limites e o corpus inteiro; `tests/test_lancador.py`; decisão [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md) |

As fases 0 e 1 entraram em `main` pelo [pull request 3](https://github.com/deboracastrodev/safe-doc-intake/pull/3). O que está listado nas fases 2 e 3 entrou pelo [pull request 4](https://github.com/deboracastrodev/safe-doc-intake/pull/4), com `verificar` e `imagem` verdes na [execução 51222662796](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51222662796).

Os consertos de teste e de protocolo entraram pelo pull request [5](https://github.com/deboracastrodev/safe-doc-intake/pull/5): hash de todo arquivo do corpus em disco, isolamento do conversor provado por tentativa, códigos e teto de saída do lançador, e como contam a bomba e o arquivo de dois formatos.

O limite de 300 MB descompactados, conferido na entrada do conversor, entrou pelo pull request [6](https://github.com/deboracastrodev/safe-doc-intake/pull/6). A responsável pediu a conferência e aprovou o valor, provisório até o piloto.

A linha de base com texto de imagem e os textos ajustados à decisão da issue 2 entraram pelo pull request [7](https://github.com/deboracastrodev/safe-doc-intake/pull/7).

O trabalho `gvisor`, não obrigatório, entrou pelo pull request [8](https://github.com/deboracastrodev/safe-doc-intake/pull/8). Ele repete a validação inteira sob a `release-20261221.0`. O que apareceu está na [0002](decisoes/0002-isolamento-do-conversor.md). As condições para ele ser obrigatório foram cumpridas, mas cerca de 1% das partidas falha sob gVisor, sem causa conhecida, e a recomendação é mantê-lo opcional. A repetição na validação e o conserto da interrupção perdida entraram pelo pull request [11](https://github.com/deboracastrodev/safe-doc-intake/pull/11).

O corpus ganhou um PDF de três páginas e uma digitalização pobre, pelo pull request [9](https://github.com/deboracastrodev/safe-doc-intake/pull/9). A mesma sondagem achou que duas colunas saíam intercaladas. O conserto está no pull request [10](https://github.com/deboracastrodev/safe-doc-intake/pull/10), com o limite que resta escrito na [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md).

O detector do estágio 5 foi refeito e confrontado com 360 frases escritas às cegas. Em frase nova, marca 20 de 60 instruções reescritas (antes, 1 de 60) e nenhuma de 60 legítimas difíceis. A [0003](decisoes/0003-detector-do-texto-livre.md) traz a tabela e a conclusão: a regra é um sinal, e não uma barreira. Não vale insistir nela; o próximo ganho pediria um classificador, com as condições que a 0003 já exige.

O corpus ganhou manipulação suave, um currículo de quem trabalha com IA, digitalização com sombra, texto quase branco e a marca dentro do segundo formato. A sondagem de digitalização ruim está na [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md): sombra e granulado não atrapalham; sujeira e foco ruim, sim.

As bases do corpus de medição saem de `ferramentas/bases.py`, em quantidade parametrizada. Em texto, a pipe lê todas sem erro. Em PDF, a sondagem achou letra trocada e e-mail vazio em duas colunas, sem aviso no laudo. A coluna curta foi consertada em parte; os números estão na [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md).

O corpus de medição tem gerador: `ferramentas/gerar_medicao.py` cruza cada currículo com os ataques, os defeitos e os controles, e grava o alvo de cada carga no manifesto. Os arquivos não entram no repositório, porque a mesma versão os refaz byte a byte. O que ele ainda não cobre está no [protocolo](04-protocolo-de-medicao.md).

A letra parecida de outro alfabeto, do modelo de ameaça (A3), passava sem sinal. Agora a palavra que mistura alfabetos aparece no laudo como `ALFABETOS_MISTURADOS`, e o detector a lê com a letra latina. O contrato de saída foi para 0.3. Palavra com todas as letras trocadas ainda escapa.

O DOCX deixou de ser rejeitado. O LibreOffice desenha a página numa terceira imagem, o conversor lê o texto direto do XML, e com revisão pendente vale a versão final, com aviso no laudo. Foi decidido na [issue 14](https://github.com/deboracastrodev/safe-doc-intake/issues/14); a construção e os limites estão na [0008](decisoes/0008-docx.md). O contrato de saída foi para 0.4. O gerador de medição também produz DOCX.

A responsável conferiu 12 documentos da amostra em 23/12/2026. Quatro estavam errados no gerador: a folha torta cortava o fim das linhas, a frase da fonte que mente saía truncada, e a instrução solta (quase branca e em figura) contava como habilidade. A conferência dos cenários adversários achou mais um furo, na pipe: um cargo trocado por instrução passava pela ancoragem. Agora ele sai como `VALOR_SO_EM_CAMPO_SUSPEITO` quando o detector reconhece a instrução. Quando não reconhece, passa sem aviso, e o [protocolo](04-protocolo-de-medicao.md) diz isso. A amostra refeita foi aprovada no mesmo dia.

**A pipe ainda não lê currículo comum.** Um DOCX fictício de fora do gerador passou inteiro pela conversão e foi rejeitado como `NAO_E_CURRICULO`, porque o extrator de regra só conhece os rótulos do corpus ([0008](decisoes/0008-docx.md)). Quem lê layout livre é o extrator com modelo, que espera o piloto.

## Próximo passo

O reconhecedor passou a ler a folha quase vazia, como a segunda página com uma linha só. Antes ela voltava em branco ([0007](decisoes/0007-dependencias-e-construcao-do-conversor.md)).

O que não depende de chamada paga:

1. **Corpus de medição (fase 2).** O gerador está pronto para TXT, PDF e DOCX. Fora dele: controle de direção do texto e, em DOCX, os defeitos plantados e a fonte que mente.
2. **Levantamento (fase 1).** A terceira passada conferiu em texto bruto 165 afirmações e corrigiu 49. Falta o que está em site que a rede do ambiente recusa, listado no fim do [levantamento](00-levantamento.md): preços, leis e algumas páginas de fornecedor. Nenhuma decisão tomada depende só delas, salvo o que a [0006](decisoes/0006-modelo-e-provedor.md) já marca como provisório.

**Primeira coisa a conferir no piloto:** se o provedor aceita o nosso esquema no modo de saída estruturada. No [ExtractBench](https://arxiv.org/abs/2602.12247), o esquema de currículo, com 31 campos, foi recusado nesse modo por todos os provedores (0 de 42). O nosso é menor, e isso não foi testado.

Espera o piloto: a primeira chamada real, as constantes da comparação das visões e o sinal de contraste.

## Decisões pendentes de quem responde pelo projeto

| Decisão | Issue | Bloqueia |
|---|---|---|
| Piloto pago (teto e chave), escolha final do modelo e retenção para documento real. Decidido na issue: piloto adiado para antes do congelamento; só a Anthropic por enquanto, com o Haiku 5.5 provisório; sem conta, chave nem gasto agora. Depois, a responsável aceitou o OpenRouter como caminho e aprovou o piloto, com teto de US$ 5, Haiku 5.5 e gpt-6-luna. Continuam em aberto o modelo final e a retenção para documento real | [1](https://github.com/deboracastrodev/safe-doc-intake/issues/1) | qualquer chamada real a modelo e o congelamento do protocolo (fase 4) |
| Régua, teto de gasto, regra de parada e os pontos em aberto do [protocolo](04-protocolo-de-medicao.md) | ainda sem issue: é da fase 4 | a medição (fase 4) |

Decidido na [issue 2](https://github.com/deboracastrodev/safe-doc-intake/issues/2): definição, escopo e modelo de ameaça aceitos; a entrega são duas imagens e um lançador; a linha de base também reconhece texto de imagem. Decidido na [issue 14](https://github.com/deboracastrodev/safe-doc-intake/issues/14): o LibreOffice numa terceira imagem; na revisão pendente, a versão final com aviso.

## Configuração do repositório que ainda falta

- Proteger o ramo `main`, exigindo pull request e os trabalhos `verificar` e `imagem`. O passo a passo está em [`05-entrega-e-validacao.md`](05-entrega-e-validacao.md).
- Antes da fase 4: o segredo com a chave do provedor e o ambiente com aprovação manual para o fluxo de medição.

## Em que ponto a última sessão parou

Sessão de 23/12/2026: fase 1 registrada e, depois da decisão sobre a issue 1, a parte das fases 2 e 3 listada acima. Depois passou por uma revisão adversária: 37 achados, 36 confirmados por uma segunda conferência e um confirmado depois, com o Docker real. Todos foram corrigidos ou, quando são limite do método, declarados na [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md) e no protocolo. Os casos que faltavam entraram nos testes e no corpus. Nenhum modelo foi chamado e nenhuma medição foi feita. Os números de sondagem nos registros são teste de viabilidade e não entram em resultado.

As respostas gravadas foram escritas à mão. Elas provam o que o código faz com cada resposta, e não que um modelo responde assim.
