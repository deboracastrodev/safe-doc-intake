# Estado do projeto

Atualizado em 23/12/2026. Quem trabalha no repositório atualiza este arquivo no fim de cada sessão.

## Fase atual

**Fase 1: levantamento conferido e decisões. Ainda aberta.** Cinco registros de decisão estão aceitos, e o modelo tem escolha **provisória**: Haiku 5.5, da Anthropic. O resultado valerá para um modelo só, e a comparação entre provedores fica em aberto. As fases 2 e 3 seguem no que não depende de chamada paga, por decisão de quem responde pelo projeto. A fase 0 está entregue, menos o aceite de quem responde pelo projeto.

## O que já entrou

| Fase | Entrega | Prova |
|---|---|---|
| 0 | Definição, objetivos, especificação, protocolo em rascunho, estrutura de entrega e plano | `docs/01` a `docs/06` |
| 0 | Esqueleto da pipe, com os sete estágios, extrator por regra e contrato de saída | 40 testes; trabalho `verificar` verde |
| 0 | Imagem de contêiner validada sem rede, sem privilégio e sem escrita | trabalho `imagem` verde |
| 1 | Levantamento, com as fontes que sustentam as decisões relidas em texto bruto e corrigidas | [`00-levantamento.md`](00-levantamento.md) |
| 1 | Decisões 0001 a 0005: conversor, isolamento, detector, coerência e texto em imagem | [`decisoes/`](decisoes/README.md) |
| 1 | Opções de modelo e provedor, com custo e retenção, e a escolha provisória | [`0006`](decisoes/0006-modelo-e-provedor.md) |
| 1 | Especificação alinhada às decisões. **O código ainda não acompanha**: é da fase 3 | [`03-especificacao.md`](03-especificacao.md) |

A entrega da fase 1 está no [pull request 3](https://github.com/deboracastrodev/safe-doc-intake/pull/3), **aguardando merge** de quem responde pelo projeto, porque encosta nos pontos da issue 2. A prova da execução do Actions está nos trabalhos `verificar` e `imagem` dele.

## Próximo passo

**Na fase 1**, o que não depende de resposta:

1. Conferir a licença do dicionário do RapidOCR, a única pendência de licença da decisão 0001.
2. Ler o que resta do levantamento. O "pronto quando" pede cada afirmação conferida, e a segunda passada cobriu só o que sustenta decisão. Boa parte do que falta está em sites que a rede do ambiente bloqueia, como `huggingface.co`, `aclanthology.org`, `openai.com` e `labs.cloudsecurityalliance.org`. Liberar cada um depende de quem responde pelo ambiente.

**Na fase 2**, que já pode começar em paralelo:

1. Gerador de PDF sintético, reproduzível byte a byte, com pelo menos uma variante por classe de ataque.
2. Casos que as decisões pediram: página em duas colunas, fonte pequena, e-mail e URL, página digitalizada, texto só em imagem, sobreposição de períodos no limite, e negativos difíceis para o detector.
3. Gerador de DOCX sintético, depois do PDF.

A linha de base ingênua usa o mesmo extrator com modelo. O código pode ser escrito com respostas gravadas; rodar de verdade espera o piloto.

## Decisões pendentes de quem responde pelo projeto

| Decisão | Issue | Bloqueia |
|---|---|---|
| Piloto pago (teto e chave), escolha final do modelo e retenção para documento real. O provisório está decidido: Haiku 5.5, sem gasto agora | [1](https://github.com/deboracastrodev/safe-doc-intake/issues/1) | qualquer chamada real a modelo e o congelamento do protocolo (fase 4) |
| Aceitar a definição, o escopo e o modelo de ameaça; forma da entrega; classe A5 em H1 | [2](https://github.com/deboracastrodev/safe-doc-intake/issues/2) | o fechamento da fase 0 |
| Régua, teto de gasto, regra de parada e os pontos em aberto do [protocolo](04-protocolo-de-medicao.md) | ainda sem issue: é da fase 4 | a medição (fase 4) |

## Configuração do repositório que ainda falta

- Proteger o ramo `main`, exigindo pull request e os trabalhos `verificar` e `imagem`. O passo a passo está em [`05-entrega-e-validacao.md`](05-entrega-e-validacao.md).
- Antes da fase 4: o segredo com a chave do provedor e o ambiente com aprovação manual para o fluxo de medição.

## Em que ponto a última sessão parou

Sessão de 23/12/2026: decisões 0001 a 0005 escritas, a 0006 preparada e as issues 1 e 2 abertas. Nenhum código da pipe mudou, nenhum modelo foi chamado e nenhuma medição foi feita. Os números de sondagem nos registros são teste de viabilidade e não entram em resultado.
