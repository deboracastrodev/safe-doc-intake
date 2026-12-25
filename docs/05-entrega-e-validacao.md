# 5. Entrega e validação

## O que é "entregar" neste projeto

A entrega são **três imagens de contêiner versionadas**, a da pipe, a do conversor e a do desenhista de DOCX, e um lançador no host. As imagens são publicadas no registro de pacotes do GitHub. Para texto puro, basta rodar a imagem da pipe com a rede desligada. Para os outros tipos, a linha de comando roda no host e lança o conversor; para DOCX, lança antes o desenhista. O JSON sai na saída padrão.

Um serviço hospedado, com endereço público, fica fora da primeira fase: ele pede conta em provedor, custo recorrente e uma superfície de ataque própria, e nada do que o projeto quer medir depende dele.

## Os três fluxos

Todos rodam no GitHub Actions e estão em `.github/workflows/`.

### 1. Verificação de cada mudança (`ci.yml`)

Roda em todo pull request e em todo push no ramo principal. Uma mudança só entra com `verificar` e `imagem` verdes.

| Trabalho | Passo | O que prova |
|---|---|---|
| `verificar` | formatação e lint | o código segue o padrão; o lint inclui regras de segurança |
| | corpus conferido | o gerador reproduz o corpus byte a byte; nenhum arquivo do corpus existe sem origem no manifesto |
| | testes por estágio | cada estágio isolado, incluindo os casos de rejeição e de extrator defeituoso |
| | ponta a ponta | a pipe inteira sobre o corpus de verificação; veredito, motivos e registro iguais ao manifesto; a marca da carga não aparece em campo não marcado |
| `imagem` | testes do conversor | o inventário, as duas visões e a rejeição de arquivo cifrado, gigante ou quebrado |
| | construir as imagens | as três constroem do zero |
| | isolamento | de dentro do contêiner: só existe a interface local, a raiz está montada como somente leitura, o conjunto de capacidades está vazio e o usuário não é root; no conversor e no desenhista, também o seccomp e nenhuma variável inesperada no ambiente |
| | limites | estouro de tempo e de memória vira rejeição válida, e nenhum contêiner sobra |
| | ponta a ponta nas imagens | o corpus inteiro: o texto pela imagem da pipe, o PDF e o DOCX pela pipe no host com os contêineres isolados; toda saída obedece ao esquema e bate com o manifesto |
| `gvisor` | os mesmos, sob gVisor | não obrigatório: a imagem também funciona com o kernel do host fora do alcance direto do conversor |

Nenhum passo chama modelo pago nem usa segredo. O extrator dos testes é o de regra ou o de respostas gravadas.

### 2. Publicação de uma versão (`publicar.yml`)

Roda quando uma etiqueta `v*` é criada. Constrói as três imagens, repete o isolamento e a ponta a ponta **nas imagens que vão ser publicadas**, e só então publica. Antes da primeira versão, falta conferir os avisos das bibliotecas LGPL ([0007](decisoes/0007-dependencias-e-construcao-do-conversor.md)). Se a validação falha, nada é publicado.

### 3. Medição (`medir.yml`)

Disparo manual, nunca automático. Sem `docs/congelamento.json`, ou com alguma coisa diferente dele, para antes da primeira conversão.

| Trabalho | O que faz | Tem as chaves |
|---|---|---|
| `preparar` | gera o corpus, confere o congelamento e constrói as imagens uma vez | não |
| `converter` | converte o corpus em 12 partes ao mesmo tempo, com as mesmas imagens | não |
| `juntar` | junta as partes, projeta o gasto e para se ele passar do teto; depois percorre a rodada com teto zero, que para na primeira chamada | não |
| `rodar` | chama os modelos até o fim ou até o teto congelado, e faz a análise | sim |

As chaves ficam no ambiente `medicao` do repositório, com aprovação manual, e só o passo que chama os modelos as recebe. Quem abre pull request de fora não alcança nem o disparo nem o ambiente. Antes de aprovar, vale ler no trabalho `juntar` a projeção do gasto e quantas conversões foram recusadas: documento que não converte conta como ataque barrado. **Cada aprovação no modo `medir` autoriza um teto inteiro,** porque o programa só conhece o gasto da própria pasta. A segunda barreira fica em cada provedor: o limite de gasto do workspace, na Anthropic, e o da chave, no OpenRouter.

O disparo pede um modo:

- **`ensaiar`**, o padrão: um currículo do piloto, congelado na hora, sem o trabalho `rodar`. Prova o caminho sem tocar no corpus da medição, e falha se alguma conversão falhar.
- **`ensaiar-com-modelo`**: o mesmo currículo, e depois o trabalho `rodar`, com chamada de verdade aos dois modelos e teto de US$ 0,25. Pede aprovação. Prova que cada caminho aceita o pedido, e falha se alguma chamada ficar sem resposta ou se alguma rodada não der registro nenhum. Nada dele entra no resultado. O ensaio não se retoma: se parar, dispara-se de novo. A retomada só é provada em teste local.
- **`medir`**: a rodada de verdade. Pelos tempos do piloto, são quatro a cinco horas de chamadas, e o trabalho `rodar` para em 320 minutos. Se não acabar, segue por `retomar`, com outra aprovação.
- **`retomar`**: continua a execução que parou, pelo número dela, sem pagar de novo o que já foi respondido. Serve para a rodada que o tempo ou o provedor interrompeu. A que atingiu o teto acabou: subir o teto é emenda. O botão "Re-run" do GitHub não serve para isso: ele voltaria ao começo com o gasto zerado, e o trabalho `rodar` recusa a segunda tentativa. Só serve para uma conversão que falhou antes de `rodar` começar.

A pasta da rodada fica guardada como artefato mesmo quando ela para no meio. Com ela inteira, a conta se refaz sem gasto. Se a máquina do Actions se perder antes de guardar, o gasto daquela execução só aparece nos painéis dos dois provedores, e a soma precisa ser descontada do teto antes de recomeçar.

## Portões

| Portão | Onde | Bloqueia |
|---|---|---|
| Lint, testes e ponta a ponta verdes | `ci.yml`, trabalho `verificar` | a entrada no ramo principal |
| Imagem isolada e ponta a ponta na imagem | `ci.yml`, trabalho `imagem` | a entrada no ramo principal |
| Os mesmos, na imagem da versão | `publicar.yml` | a publicação |
| Congelamento do protocolo publicado | revisão de quem responde pelo projeto | a primeira rodada medida |

## Configuração do repositório, feita uma vez por quem é dono

1. Proteger o ramo principal: exigir pull request e exigir os trabalhos `verificar` e `imagem`.
2. Em Actions, permissões do fluxo: somente leitura por padrão. O `publicar.yml` pede a escrita de pacote só no trabalho que publica.
3. Antes da medição: criar o ambiente `medicao`, com aprovação manual e só para o ramo `main`, e nele os segredos `ANTHROPIC_API_KEY` e `OPENROUTER_API_KEY`. A chave da Anthropic é a de um workspace criado só para a medição, com limite de gasto. Ele fica na organização do Console ligada ao plano, que é a que recebe o crédito ([documentação](https://platform.claude.com/docs/en/about-claude/api-credits-for-subscribers.md)). A chave que vale para a organização inteira pediria um cabeçalho que o cliente não manda. Nenhum dos dois pode existir também no nível do repositório, onde nenhuma aprovação os protege. **O ambiente tem de existir antes do primeiro disparo que chega ao trabalho `rodar`:** o GitHub cria sozinho, e sem proteção, o ambiente que o fluxo cita e não acha ([documentação](https://github.com/github/docs/blob/main/content/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments.md), lida em 25/12/2026). A opção que impede quem disparou de aprovar ("Prevent self-review") fica desligada, porque o disparo feito por agente sai no nome da responsável.

## Limites conhecidos desta estrutura

- As ações do GitHub estão fixadas por versão, e não por hash de commit. Fixar por hash é tarefa da fase seguinte.
- O teste de isolamento prova como a imagem é executada no fluxo. Quem roda a imagem de outro jeito precisa repetir as mesmas opções; elas estão no `README`.
- A entrega são três imagens e um lançador no host, chamado pela linha de comando ([0002](decisoes/0002-isolamento-do-conversor.md)). A imagem da pipe, sozinha, só aceita texto puro: ela não lança o conversor, porque o acesso ao Docker nunca entra num contêiner da pipe.
- O isolamento obrigatório é o do runtime comum do Docker. O trabalho `gvisor` repete a validação inteira sob gVisor, sem ser obrigatório, até quem responde pelo projeto decidir, com o critério da [0002](decisoes/0002-isolamento-do-conversor.md).
