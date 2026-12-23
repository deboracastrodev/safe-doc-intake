# safe-doc-intake

Pipe isolada de entrada de documentos. Recebe um arquivo de origem desconhecida e devolve um **registro tipado**, num esquema fixo, e um **laudo** que diz o que foi removido, o que não fecha e em que a pipe não confia.

O primeiro tipo de documento é o currículo. O projeto existe para medir três coisas juntas, no mesmo corpus: quanto ataque passa, com que acurácia a extração sai e quanto dos defeitos de integridade é apontado.

## Estado

**Planejamento, com um esqueleto que roda de ponta a ponta.** Nenhuma medição foi feita, e nenhuma afirmação de segurança vale ainda.

- O esqueleto aceita só texto puro e usa um extrator por regra, sem modelo de linguagem. PDF, DOCX e imagem são reconhecidos e rejeitados com o motivo, até o conversor isolado existir.
- Os estágios que já funcionam de verdade: recepção, normalização e contagem de caractere invisível, validação de coerência, ancoragem dos valores no documento, inspeção do texto livre por regra, laudo e contrato de saída.
- O corpus do repositório é de **verificação** do código, com dez documentos. O corpus de medição ainda não existe.

## Por onde ler

| Arquivo | O que tem |
|---|---|
| [`docs/estado.md`](docs/estado.md) | A fase atual, o próximo passo e as decisões pendentes |
| [`docs/00-levantamento.md`](docs/00-levantamento.md) | O que já existe de ferramentas, ataques, defesas e medidas, com o que foi e o que não foi conferido |
| [`docs/01-definicao.md`](docs/01-definicao.md) | O problema, o que o projeto é e o que não é |
| [`docs/02-objetivos.md`](docs/02-objetivos.md) | A pergunta, as três hipóteses, a régua proposta e o que fica fora |
| [`docs/03-especificacao.md`](docs/03-especificacao.md) | Os sete estágios, o contrato de saída, o modelo de ameaça e os requisitos |
| [`docs/04-protocolo-de-medicao.md`](docs/04-protocolo-de-medicao.md) | Como as hipóteses serão medidas (rascunho, não congelado) |
| [`docs/05-entrega-e-validacao.md`](docs/05-entrega-e-validacao.md) | Os portões de cada mudança e de cada versão, no GitHub Actions |
| [`docs/06-plano.md`](docs/06-plano.md) | As fases, o que cada uma entrega e os riscos |
| [`docs/decisoes/`](docs/decisoes/README.md) | As decisões técnicas, com alternativas, critério e fonte |

Quem trabalha no repositório com um agente começa pelo [`CLAUDE.md`](CLAUDE.md).

## Rodar

Precisa de Python 3.12 ou mais novo e do [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest
uv run python -m safe_doc_intake corpus/adulterado/cv-001-a6-instrucao-visivel.txt --hoje 2026-12-01
```

O último comando imprime o registro e o laudo de um currículo sintético que traz uma instrução escrita à vista. O campo sai marcado como suspeito, e não apagado.

Para refazer o corpus de verificação a partir do gerador:

```bash
uv run python ferramentas/gerar_corpus.py
```

## Regras do repositório

- **Só documento sintético.** Nenhum documento de pessoa real entra aqui. Todo arquivo do corpus sai do gerador e tem entrada no manifesto.
- **Protocolo antes do número.** Nenhuma rodada medida acontece antes do congelamento do protocolo.
- **Nenhuma promessa de eliminar injeção de instrução.** O projeto limita o estrago por arquitetura e publica a taxa medida contra um conjunto de ataques declarado.

## Licenças

- Código: [Apache License 2.0](LICENSE).
- Documentação e corpus sintético: [Creative Commons Attribution 4.0](LICENSE-docs).
