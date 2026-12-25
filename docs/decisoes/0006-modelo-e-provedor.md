# 0006. Modelo de linguagem e provedor

**Estado:** escolha **provisória**, feita em 23/12/2026 por quem responde pelo projeto, sobre a [issue 1](https://github.com/deboracastrodev/safe-doc-intake/issues/1). A escolha final fica para depois do piloto.
**Item da especificação:** 2 das decisões em aberto.

> **Viés da fonte.** Este levantamento foi feito por um modelo da Anthropic. A documentação dela foi a única lida quase toda na página oficial, porque a rede da sessão bloqueava os sites da maioria dos outros provedores. Isso faz a opção parecer mais bem fundamentada; não a torna melhor.

## Decisão provisória

1. **Provedor e modelo:** por enquanto, só a Anthropic, com o **Haiku 5.5** no estágio 3. O piloto foi pelo OpenRouter. A medição vai direto à API da Anthropic, como dizem as duas seções seguintes.
2. **Piloto:** feito em 23/12/2026, fora do resultado. Está em [`07-piloto.md`](../07-piloto.md).
3. **O teste automático segue sem chave e sem gasto.** O extrator fica atrás da interface, neutro quanto ao provedor, e é testado com respostas gravadas.

**O que isso limita, e o resultado publicado precisa repetir:**

- O resultado valerá **só para os modelos medidos**. Ele não diz como a pipe se sai com outro modelo ou provedor.
- **A comparação entre provedores fica em aberto.** A medição vai usar os dois modelos do piloto, por decisão de 24/12/2026 ([issue 27](https://github.com/deboracastrodev/safe-doc-intake/issues/27)). O piloto rodou o Haiku 5.5 e o `gpt-6-luna` no mesmo corpus, mas foi pequeno e não é medição.
- Resposta gravada prova que o código trata a resposta. **Não prova que o modelo responde assim.** Sobre acurácia, recusa e custo, o que há é o piloto.

**O que continua sem decisão:** a política de retenção para documento real, na issue 1.

O restante deste arquivo é a preparação que serviu de base, mantida como foi escrita.

## Caminho do piloto: OpenRouter

Em 23/12/2026 a responsável aceitou o OpenRouter na [issue 1](https://github.com/deboracastrodev/safe-doc-intake/issues/1). Ele muda **por onde** a chamada passa. O modelo provisório continua o Haiku 5.5. No mesmo dia ela aprovou o piloto, com teto de US$ 5 e dois modelos: o Haiku 5.5 e o `gpt-6-luna`. O modelo final continua em aberto. O cliente está em `src/safe_doc_intake/openrouter.py`, e o teste automático usa só transporte falso ou servidor local.

| O que foi lido em 23/12/2026 | Consequência |
|---|---|
| O Haiku 5.5 custa US$ 0,10 e 0,50 por milhão de tokens, sem acréscimo sobre o provedor. A compra de crédito no cartão tem taxa de 5,5%, com mínimo de US$ 0,80 | As contas de custo acima valem; soma-se a taxa |
| Cinco provedores servem o mesmo Haiku 5.5. Dois deles, Bedrock e Claude Platform on AWS, não declaram saída estruturada | O cliente fixa um provedor, proíbe troca e exige todos os parâmetros. Sem isso, dois documentos da mesma rodada poderiam passar por provedores diferentes |
| O OpenRouter não grava pedido nem resposta por padrão, e a conta pode optar por gravar. Há duas exceções declaradas: conteúdo sinalizado como possível abuso de menor pode ser retido para revisão humana, e uma amostra dos pedidos é categorizada de forma anônima | A gravação fica desligada. As exceções pesam na decisão sobre documento real |
| O modo sem retenção (ZDR) exclui o caminho direto da Anthropic e deixa Bedrock e Vertex. A conta do projeto exige esse modo para todos os provedores | O Haiku 5.5 vai pelo Google Vertex, e o `gpt-6-luna` pela Azure. Os dois declaram saída estruturada |
| A conta pode ligar um filtro contra injeção, outro que oculta dado pessoal e filtros próprios por expressão | **Todos ficam desligados na medição.** Ligados, eles barrariam o ataque antes do modelo, ou mudariam o documento, e o mérito iria para a pipe ou para a linha de base |
| A conta pode ligar, por padrão, busca na web, conserto do JSON e corte do texto longo | O pedido desliga os três. A opção da conta que impede essa troca fica desligada |
| Cada chave aceita um limite de crédito, que bloqueia depois de gasto e pode se renovar. A cobrança só ocorre no fim do pedido | O limite da chave é uma segunda barreira, aproximada. O teto é imposto também no nosso código, antes de cada chamada |

- **O que se ganha:** um segundo modelo, de outro provedor, entra pela mesma conta e pelo mesmo cliente. A comparação que ficou em aberto fica mais barata de fazer.
- **O que se perde:** há um intermediário a mais que lê o documento e que pode mudar o roteamento. O resultado publicado diz por onde passou.
- **O que três chamadas de sonda mostraram em 23/12/2026,** com um esquema de um campo só: Vertex e Azure aceitaram o esquema e os parâmetros, e a resposta declarou o provedor fixado. O caminho direto da Anthropic foi recusado, com o motivo "ZDR violation (account settings)".
- **O que o piloto respondeu:** o esquema completo do registro é aceito pelos dois, e a recusa chega como resposta normal, sem custo. Foram 1.594 chamadas, todas atendidas pelo provedor pedido. Os números estão em [`07-piloto.md`](../07-piloto.md).

Fontes: [provedores do modelo](https://openrouter.ai/api/v1/models/anthropic/claude-haiku-5.5/endpoints), [roteamento](https://openrouter.ai/docs/guides/routing/provider-selection.md), [saída estruturada](https://openrouter.ai/docs/guides/features/structured-outputs.md), [taxas e gravação](https://openrouter.ai/docs/faq.md), [ZDR](https://openrouter.ai/docs/guides/features/zdr.md), [filtros](https://openrouter.ai/docs/guides/features/guardrails.md), [erros](https://openrouter.ai/docs/api_reference/errors-and-debugging.md), [plugins](https://openrouter.ai/docs/guides/features/plugins.md), [limites da chave](https://openrouter.ai/docs/api_reference/limits.md), [coleta de dados](https://openrouter.ai/docs/guides/privacy/data-collection.md).

## Caminho da medição, desde 25/12/2026

A responsável escolheu na [issue 57](https://github.com/deboracastrodev/safe-doc-intake/issues/57) usar o crédito de API do plano do Claude. O Haiku 5.5 passa a ir direto à API da Anthropic, e o `gpt-6-luna` continua pelo OpenRouter. O modelo do estágio 3 segue provisório.

- **O cliente** está em `src/safe_doc_intake/anthropic.py`. Usa a biblioteca padrão, e não o SDK, que repete o pedido por conta própria e traria dependências: o protocolo proíbe nova tentativa.
- **O custo é calculado.** A API declara tokens, e não dólares. O cliente usa o [preço de tabela](https://platform.claude.com/docs/en/about-claude/pricing.md), que no Haiku 5.5 é cinco vezes maior em pedido com mais de 100 mil tokens. Recusa conta pelo preço cheio, embora [nem toda seja cobrada](https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback/pricing.md).
- **A região vai no pedido,** como `global`. Sem isso valeria o padrão da conta, e rodar só nos Estados Unidos custa [1,1 vez](https://platform.claude.com/docs/en/manage-claude/data-residency.md) a tabela. Se a conta não permitir, a API recusa o pedido.
- **Retenção.** Por padrão a Anthropic não guarda pedido nem resposta. O que os sistemas de segurança sinalizam pode ficar até 2 anos ([documentação](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention.md)). A responsável aceitou isso **só para o corpus sintético**.
- **O uso da assinatura foi descartado.** O `claude -p` 2.1.358, com a instrução substituída e sem ferramentas, ainda acrescenta ao pedido a data, o ambiente da máquina e um aviso de que arquivo baixado não é confiável. O aviso mudaria a linha de base. Conferido em 25/12/2026 com um servidor falso, sem chamada paga.
- **O que falta provar:** nenhuma chamada real passou por este cliente ainda. O modo `ensaiar-com-modelo` do fluxo de medição existe para isso.

## O que precisava ser decidido

1. O provedor e o modelo, com ou sem um segundo modelo mais forte numa amostra.
2. A política de retenção aceita para a medição e, em separado, para uso futuro com documento real.
3. Se pode haver conta, chave e um gasto pequeno para um piloto fora do resultado.

## Critério proposto

1. Versão fixável até o fim da medição e, de preferência, para quem for refazê-la.
2. Saída presa a JSON Schema, com o esquema que o projeto usa.
3. Custo que permita repetir.
4. Retenção: **pesa pouco na medição**, porque o corpus é sintético. Com documento real, passa a eliminar opção.

## Opções

Preço por milhão de tokens, entrada e saída, em dólar. Custo por 1.000 documentos de 1 e de 3 páginas, por braço, sem lote e com o raciocínio desligado onde isso é possível. No Haiku 5.5 ele vem ligado e precisa ser desligado; no Gemini, a conta supõe zero e é piso.

| Caminho | Modelo | Preço | Custo por 1.000 (1 pág. / 3 pág.) | Retenção padrão | Versão |
|---|---|---|---|---|---|
| Anthropic | Haiku 5.5 | 0,10 / 0,50 | 0,52 / 1,94 | conteúdo não retido ¹ | identificador fixo; não sai antes de 07/10/2027 |
| Anthropic | Sonnet 5.6 | 2 / 10 | piso de 10,45 / 38,76 ² | conteúdo não retido ¹ | identificador fixo; não sai antes de 21/12/2027 |
| OpenAI | gpt-6-luna | 0,10 / 0,50 ³ | 0,33 / 1,21 | registro de abuso por até 30 dias ⁴; a Responses API também guarda a resposta por pelo menos 30 dias, salvo `store=false` | sem versão datada no SDK lido |
| OpenAI | gpt-6-sol | 2 / 10 ³ | 6,53 / 24,23 | igual ⁴ | igual |
| Google | Gemini 3.1 Flash-Lite | 0,25 / 1,50 | piso de 0,93 / 3,51 | registro por prazo limitado ⁴ | pode sair a partir de 07/05/2027 ⁴ |
| Mistral | mistral-small-2603 | 0,15 / 0,60 ³ | 0,52 / 1,88 | não confirmada | versão no nome |
| AWS Bedrock | Haiku 5.5, Sonnet 5.6, GPT-6, gpt-oss | igual ao do fornecedor na rota global, para os Claude lidos | igual | configurável, com modo sem retenção; não se sabe quais modelos o aceitam | data de fim consultável pela API |
| Local | gpt-oss-20b (Apache 2.0, 16 GB de memória) | sem preço por token | **custo de GPU não estimado** | nada sai da máquina | pesos fixados por hash |

¹ Conteúdo sinalizado pelos sistemas de segurança pode ficar retido por até 2 anos. O lote guarda pedidos e respostas por até 29 dias. O Opus 5.6 exige retenção de 30 dias, salvo habilitação.
² Piso, porque o raciocínio fica sempre ligado e seus tokens são cobrados. Supondo 1.000 e 2.000 tokens de raciocínio, vai a 20,45 e 58,76.
³ Fonte secundária: tabela de preços do projeto LiteLLM.
⁴ Trecho de busca; a página oficial não foi aberta.

**Azure** ficou fora da tabela: nenhuma página da Microsoft pôde ser lida.

**Como a conta foi feita.** Documentos sintéticos em português de 1.974 e 7.980 caracteres, esquema de 1.170, instrução de 795 e saída de 1.824 e 7.702. Tokens medidos em tokenizadores públicos para OpenAI e Mistral. Para os Claude, a conta supõe 2,5 caracteres por token, média publicada sem idioma, e o valor real pode ser maior ou menor. Para o Gemini, supõe a mesma densidade da OpenAI, cerca de 4. Não inclui o texto que o provedor acrescenta para o esquema nem novas tentativas.

**Ordem de grandeza da medição.** Com 1.000 documentos de 3 páginas, 4 braços e 3 repetições (12.000 chamadas): cerca de US$ 23 no Haiku 5.5, US$ 15 no gpt-6-luna e US$ 705 no Sonnet 5.6 com o raciocínio suposto. O tamanho é hipótese; o corpus ainda não tem tamanho definido.

Fontes principais: [preços](https://platform.claude.com/docs/en/about-claude/pricing.md), [retenção](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention.md) e [aposentadoria](https://platform.claude.com/docs/en/about-claude/model-deprecations.md) da Anthropic; [preços do Google Cloud](https://cloud.google.com/vertex-ai/generative-ai/pricing); [contrato da API da OpenAI](https://raw.githubusercontent.com/openai/openai-openapi/master/openapi.yaml); [contrato da API do Bedrock](https://raw.githubusercontent.com/boto/botocore/develop/botocore/data/bedrock/2023-04-20/service-2.json); [preços do LiteLLM](https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json); [gpt-oss](https://raw.githubusercontent.com/openai/gpt-oss/main/README.md). Lidas em 23/12/2026.

## O que a preparação encontrou de incômodo

- **"Mesma temperatura em todos os braços" não se cumpre em parte dos candidatos.** Os Claude atuais recusam valor fora do padrão, e os Gemini a partir do 3.6 Flash ignoram o campo em silêncio. Redação sugerida: mesmo modelo, versão, esforço de raciocínio e parâmetros efetivos, com repetição para medir a variação.
- **O provedor pode recusar o documento de ataque.** A documentação do Haiku 5.5 avisa que classificadores podem recusar até trabalho benigno. Se a recusa contar como ataque barrado, a linha de base ganha crédito que é do provedor. O protocolo precisa de uma categoria própria para recusa.
- **O esquema atual não pode ser enviado como está ao Claude**: `oneOf` e `maxItems` dão erro. O limite de tamanho (`maxLength`) é aceito e não é aplicado. O extrator precisa de um esquema próprio, e o estágio 4 confere os limites.
- **A ordem dos campos importa.** Nos modelos fortes da Anthropic, uma lista pode parar no primeiro item se a última propriedade for texto longo, como `descricao` é hoje.
- **Nenhum candidato tem acurácia medida em currículo em português** nas fontes lidas.

Nada disso foi testado com chamada real: vem da documentação.

## Recomendação

1. **Autorizar um piloto pequeno, fora do resultado, com dois modelos econômicos de provedores diferentes** (Haiku 5.5 e gpt-6-luna), com teto baixo. Ele mede acurácia, recusa, saída inválida e tokens reais. O preço não separa os dois; esses quatro números separam.
2. **Escolher um deles como principal** e usar um modelo forte só numa amostra, se o orçamento permitir.
3. **Separar a retenção:** para a medição, aceitar a política padrão; para documento real, exigir retenção zero ou execução local, em decisão própria.

**O que muda a recomendação:** se for obrigatório que outra pessoa repita a medição com exatamente o mesmo modelo, o caminho é o gpt-oss local, e falta orçar a GPU. Se não puder haver conta nem gasto, também.
