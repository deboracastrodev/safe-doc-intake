# 5. Entrega e validação

## O que é "entregar" neste projeto

A entrega são **três imagens de contêiner versionadas**, a da pipe, a do conversor e a do desenhista de DOCX, e um lançador no host. As imagens são publicadas no registro de pacotes do GitHub. Para texto puro, basta rodar a imagem da pipe com a rede desligada. Para os outros tipos, a linha de comando roda no host e lança o conversor; para DOCX, lança antes o desenhista. O JSON sai na saída padrão.

Um serviço hospedado, com endereço público, fica fora da primeira fase: ele pede conta em provedor, custo recorrente e uma superfície de ataque própria, e nada do que o projeto quer medir depende dele.

## Os três fluxos

Todos rodam no GitHub Actions. Os dois primeiros estão em `.github/workflows/`; o terceiro entra na fase de medição.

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

### 3. Medição (fase de medição, ainda não existe)

Disparo manual, nunca automático. Recebe o braço, o corpus e o teto de gasto; lê a chave do provedor de um segredo do repositório; para ao atingir o teto; guarda o resultado bruto como artefato. Não roda em pull request de fora do repositório, para o segredo não ficar ao alcance de código de terceiro.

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
3. Antes da fase de medição: criar o segredo com a chave do provedor do modelo e um ambiente com aprovação manual para o fluxo de medição.

## Limites conhecidos desta estrutura

- As ações do GitHub estão fixadas por versão, e não por hash de commit. Fixar por hash é tarefa da fase seguinte.
- O teste de isolamento prova como a imagem é executada no fluxo. Quem roda a imagem de outro jeito precisa repetir as mesmas opções; elas estão no `README`.
- A entrega são três imagens e um lançador no host, chamado pela linha de comando ([0002](decisoes/0002-isolamento-do-conversor.md)). A imagem da pipe, sozinha, só aceita texto puro: ela não lança o conversor, porque o acesso ao Docker nunca entra num contêiner da pipe.
- O isolamento obrigatório é o do runtime comum do Docker. O trabalho `gvisor` repete a validação inteira sob gVisor, sem ser obrigatório, até quem responde pelo projeto decidir, com o critério da [0002](decisoes/0002-isolamento-do-conversor.md).
