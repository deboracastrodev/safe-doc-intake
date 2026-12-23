# 5. Entrega e validação

## O que é "entregar" neste projeto

A entrega é uma **imagem de contêiner versionada**, publicada no registro de pacotes do GitHub, com a linha de comando da pipe como ponto de entrada. Quem consome roda a imagem com a rede desligada e recebe o JSON na saída padrão.

Um serviço hospedado, com endereço público, fica fora da primeira fase: ele pede conta em provedor, custo recorrente e uma superfície de ataque própria, e nada do que o projeto quer medir depende dele.

## Os três fluxos

Todos rodam no GitHub Actions. Os dois primeiros estão em `.github/workflows/`; o terceiro entra na fase de medição.

### 1. Verificação de cada mudança (`ci.yml`)

Roda em todo pull request e em todo push no ramo principal. Uma mudança só entra com os dois trabalhos verdes.

| Trabalho | Passo | O que prova |
|---|---|---|
| `verificar` | formatação e lint | o código segue o padrão; o lint inclui regras de segurança |
| | corpus conferido | o gerador reproduz o corpus byte a byte; nenhum arquivo do corpus existe sem origem no manifesto |
| | testes por estágio | cada estágio isolado, incluindo os casos de rejeição e de extrator defeituoso |
| | ponta a ponta | a pipe inteira sobre o corpus de verificação; veredito, motivos e registro iguais ao manifesto; a marca da carga não aparece em campo não marcado |
| `imagem` | construir a imagem | a imagem constrói do zero |
| | isolamento | de dentro do contêiner, com a rede desligada, uma tentativa de conexão falha; o contêiner roda sem privilégio e com o sistema de arquivos somente leitura |
| | ponta a ponta na imagem | o mesmo corpus, agora pela imagem; toda saída obedece ao esquema e bate com o manifesto |

Nenhum passo chama modelo pago nem usa segredo. O extrator dos testes é o de regra.

### 2. Publicação de uma versão (`publicar.yml`)

Roda quando uma etiqueta `v*` é criada. Constrói a imagem, repete o isolamento e a ponta a ponta **na imagem que vai ser publicada**, e só então publica. Se a validação falha, nada é publicado.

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
- No esqueleto, o contêiner é a pipe inteira. Quando o conversor de PDF existir, ele vira um contêiner à parte, e o teste de isolamento passa a valer para ele. A entrega passa então a ter duas imagens e um lançador no host, chamado pela linha de comando (decisão [0002](decisoes/0002-isolamento-do-conversor.md)).
- O teste de rede aceita qualquer erro de conexão, até o de um host sem rota, e o de escrita usa `/tmp`. Os dois mudam junto com o conversor, na fase 3.
