# Instruções para agentes neste repositório

Este arquivo vale para qualquer sessão de agente que trabalhe aqui. Ele basta para começar: não dependa de conversa anterior.

## O que é

Uma pipe isolada de entrada de documentos, com currículo como primeiro caso. O projeto existe para **medir** três coisas juntas: quanto ataque passa, com que acurácia a extração sai e quanto dos defeitos de integridade é apontado. O código serve à medição.

## Antes de mexer em qualquer coisa

Leia, nesta ordem:

1. [`docs/estado.md`](docs/estado.md): a fase atual, o que já foi feito, o próximo passo e as decisões pendentes.
2. [`docs/06-plano.md`](docs/06-plano.md): as fases e o "pronto quando" de cada uma.
3. [`docs/03-especificacao.md`](docs/03-especificacao.md): os estágios, o contrato de saída, o modelo de ameaça e os requisitos.
4. O documento da fase em que você vai trabalhar (`02-objetivos`, `04-protocolo-de-medicao`, `05-entrega-e-validacao`, `00-levantamento`).

Trabalhe na fase que o `estado.md` aponta. Não pule fase.

## Como trabalhar

- **Um ramo por mudança, e pull request para `main`.** Nunca faça push direto em `main`.
- **Antes de abrir o pull request**, rode e deixe verde:
  ```bash
  uv sync
  uv run ruff format .
  uv run ruff check .
  uv run pytest
  uv run --project conversor pytest conversor
  ```
- **No pull request**, os trabalhos `verificar` e `imagem` do GitHub Actions precisam passar. Vermelho se conserta no mesmo pull request.
- **Merge:** com os dois trabalhos verdes, você pode mesclar (squash) uma mudança que está dentro da fase atual e não toca nenhum ponto de decisão da lista abaixo. Se não tiver permissão para mesclar, deixe o pull request pronto e registre no `estado.md`.
- **Toda mudança de comportamento vem com teste.** Mudou o corpus? Mude o gerador (`ferramentas/gerar_corpus.py`), nunca o arquivo gerado, e rode o gerador.
- **Requisito novo ou alterado** entra primeiro na especificação, depois no código.
- **No fim de cada sessão**, atualize o `docs/estado.md` no mesmo pull request ou num próprio: o que entrou, a prova (execução do Actions), o que falta e em que ponto você parou.

## Regras que não se negociam

1. **Só documento sintético.** Nenhum documento de pessoa real, nenhum currículo baixado, nenhum conjunto de dados com pessoa real. Tudo o que entra em `corpus/` sai do gerador e tem linha no manifesto.
2. **Nenhum segredo no repositório**, em commit, em log, em issue ou em saída de teste.
3. **O teste automático não chama modelo pago** nem usa segredo. O extrator dos testes é o de regra ou um de respostas gravadas.
4. **Protocolo antes do número.** Nenhuma rodada medida antes do congelamento do protocolo. Piloto não entra em resultado.
5. **Nenhuma promessa de eliminar injeção de instrução.** Toda afirmação de segurança diz o nível (estrutura ou conteúdo), o conjunto de ataques e o que ficou fora.
6. **Ataque no corpus tem carga inócua**: uma marca de texto, um canário local. Nada de código de exploração real, nada que alcance rede de terceiro.
7. **O laudo não repete conteúdo do documento** nos campos escritos pela pipe.
8. **Fonte conferida.** Não cite como fato o que o `docs/00-levantamento.md` marca como "não conferido". Número de fornecedor é alegação de fornecedor.
9. **Dependência nova:** fixe a versão, confira a licença no repositório de origem e registre em `docs/decisoes/`. Pesos de modelo com cláusula comercial não entram sem decisão de quem responde pelo projeto.
10. **Nada que crie conta, gere custo ou publique fora deste repositório** sem decisão de quem responde pelo projeto.

## Pontos de decisão: pare e pergunte

Estas decisões são de quem responde pelo projeto. Não as tome, nem por padrão.

- Mudar a definição, o que fica fora do escopo ou o modelo de ameaça.
- Escolher o modelo de linguagem e o provedor, e a política de retenção de dados do caminho.
- Fixar ou mudar a régua, o teto de gasto e a regra de parada.
- Congelar o protocolo e começar a medição.
- Emendar o protocolo depois de uma rodada.
- Incluir classe de ataque nova no modelo de ameaça.
- Publicar uma versão (criar etiqueta `v*`).

Como perguntar: abra uma issue com o título começando por `Decisão:`, com as opções, o critério, o custo de cada uma e a sua recomendação. Registre a issue no `estado.md`. Depois **siga com o que não depende da resposta**; se nada mais puder andar, pare e diga isso.

## Escrita

- Documentos em português do Brasil, com acento, para leitor de fora. Termo técnico consagrado em inglês fica em inglês.
- Nomes no código em português, como já estão. Mensagem de commit em português, dizendo o que mudou e por quê.
- Uma frase que afirma algo medido traz o número e de onde ele veio.

## O que esta estrutura ainda não tem

- Chamada a um modelo pela linha de comando: o extrator e o cliente do OpenRouter existem, e só o piloto os usa.
- Corpus de medição: o que existe em `corpus/` é só de verificação do código.
- Rodada medida: o fluxo `medir.yml` existe, e só anda com o congelamento publicado.
