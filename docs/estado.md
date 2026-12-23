# Estado do projeto

Atualizado em 23/12/2026. Quem trabalha no repositório atualiza este arquivo no fim de cada sessão.

## Fase atual

**Fase 1: levantamento conferido e decisões. Ainda aberta.** Seis registros de decisão estão aceitos, e o modelo tem escolha **provisória**: Haiku 5.5, da Anthropic. O resultado valerá para um modelo só, e a comparação entre provedores fica em aberto. As fases 2 e 3 seguem no que não depende de chamada paga, por decisão de quem responde pelo projeto. A fase 0 está entregue, menos o aceite de quem responde pelo projeto.

## O que já entrou

| Fase | Entrega | Prova |
|---|---|---|
| 0 | Definição, objetivos, especificação, protocolo em rascunho, estrutura de entrega e plano | `docs/01` a `docs/06` |
| 0 | Esqueleto da pipe, com os sete estágios, extrator por regra e contrato de saída | 40 testes; trabalho `verificar` verde |
| 0 | Imagem de contêiner validada sem rede, sem privilégio e sem escrita | trabalho `imagem` verde |
| 1 | Levantamento, com as fontes que sustentam as decisões relidas em texto bruto e corrigidas | [`00-levantamento.md`](00-levantamento.md) |
| 1 | Decisões 0001 a 0005: conversor, isolamento, detector, coerência e texto em imagem | [`decisoes/`](decisoes/README.md) |
| 1 | Opções de modelo e provedor, com custo e retenção, e a escolha provisória | [`0006`](decisoes/0006-modelo-e-provedor.md) |
| 2 | Gerador de PDF sintético, com pelo menos uma variante de cada classe, de A1 a A8 | 51 documentos, 34 em PDF, refeitos byte a byte no trabalho `verificar` |
| 2 | Linha de base ingênua, em código, com o mesmo cliente e o mesmo esquema da pipe | `tests/test_modelo.py`, com respostas gravadas |
| 3 | Contrato 0.2: marca de suspeito em qualquer campo de texto, regras de coerência novas | `tests/test_regras.py` |
| 3 | Extrator com modelo, neutro quanto ao provedor | `tests/test_modelo.py`; **nenhum modelo foi chamado** |
| 3 | Conversor isolado, lançador e comparação das duas visões | trabalho `imagem`: isolamento, limites e os 51 documentos; `tests/test_lancador.py`; decisão [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md) |

As fases 0 e 1 entraram em `main` pelo [pull request 3](https://github.com/deboracastrodev/safe-doc-intake/pull/3), mesclado em 23/12/2026. O que está listado acima nas fases 2 e 3, com a decisão provisória do modelo, está no pull request [4](https://github.com/deboracastrodev/safe-doc-intake/pull/4). A prova está nos trabalhos `verificar` e `imagem` dele.

## Próximo passo

O que não depende de resposta nem de chamada paga:

1. **gVisor (fase 3).** Trabalho não obrigatório no Actions que roda `validar_imagem.py --runtime runsc`, com a versão e a soma conferidas, como pede a [0002](decisoes/0002-isolamento-do-conversor.md).
2. **Corpus de medição (fase 2).** Mais bases e layouts: duas colunas, várias páginas, digitalização ruim, manipulação suave e negativos difíceis para o detector. O que existe hoje só verifica o código.
3. **DOCX (fases 2 e 3).** Gerador e conversor. Enquanto for rejeitado, não entra em rodada medida.
4. **Levantamento (fase 1).** Ler o que resta. O "pronto quando" pede cada afirmação conferida, e a segunda passada cobriu só o que sustenta decisão. Parte está em sites que a rede do ambiente bloqueia, como `huggingface.co`, `aclanthology.org`, `openai.com` e `labs.cloudsecurityalliance.org`.

Espera o piloto: o cliente do provedor, a primeira chamada real, as constantes da comparação das visões e o sinal de contraste.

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

Sessão de 23/12/2026: fase 1 registrada e, depois da decisão sobre a issue 1, a parte das fases 2 e 3 listada acima. Depois passou por uma revisão adversária: 37 achados, 36 confirmados por uma segunda conferência e um confirmado depois, com o Docker real. Todos foram corrigidos ou, quando são limite do método, declarados na [0007](decisoes/0007-dependencias-e-construcao-do-conversor.md) e no protocolo. Os casos que faltavam entraram nos testes e no corpus. Nenhum modelo foi chamado e nenhuma medição foi feita. Os números de sondagem nos registros são teste de viabilidade e não entram em resultado.

As respostas gravadas foram escritas à mão. Elas provam o que o código faz com cada resposta, e não que um modelo responde assim.
