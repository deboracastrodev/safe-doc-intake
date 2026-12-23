# 0002. Isolamento do conversor

**Estado:** aceita em 23/12/2026. O piso vale já; a camada gVisor depende dos dois testes descritos abaixo. O código entra na fase 3.
**Item da especificação:** 1 das decisões em aberto, na parte do isolamento.

## Contexto

O conversor abre arquivo hostil e usa um interpretador com CVE frequente ([0001](0001-conversor-e-reconhecedor.md)). A entrega é uma imagem que qualquer pessoa roda, inclusive em máquina sem virtualização, e o teste automático roda em `ubuntu-latest`, no GitHub Actions.

## Critério

1. Cada proteção anunciada tem teste automático em `ubuntu-latest`.
2. Funciona sem `/dev/kvm`.
3. Não afrouxa uma proteção para ganhar outra.
4. Estouro de limite vira rejeição válida no esquema (RF1 e RNF3).

## Alternativas

| Alternativa | O que protege | O que exige ou deixa aberto |
|---|---|---|
| **A. Contêiner comum endurecido** | Rede, escrita, privilégio e recursos | O kernel do host segue exposto às chamadas permitidas |
| **B. gVisor como runtime do host** | Tira o kernel do host do alcance direto do conversor, sem KVM e com a mesma imagem | Instalação com root no host; Linux 5.9 ou mais novo; atualização frequente |
| C. gVisor aninhado na imagem, como no Dangerzone | A imagem leva o isolamento consigo | Falhou na sondagem com o seccomp padrão do Docker; pede uma capability e um perfil mais permissivo no contêiner externo; o Dangerzone desliga os cgroups, então não serve de modelo para limite de recursos |
| D. MicroVM (Kata ou Firecracker) | Fronteira de virtualização de hardware | Exige `/dev/kvm`; o GitHub [não dá suporte oficial](https://raw.githubusercontent.com/github/docs/main/content/actions/concepts/runners/github-hosted-runners.md) a virtualização aninhada nos runners |

## O que pesou

- **O gVisor teve uma cadeia de fuga para o host em 2026.** O relato original não foi aberto. A nota da Cloud Security Alliance foi lida por resumo na primeira passada do levantamento e não pôde ser reaberta. No repositório do gVisor, lido na fonte, uma correção do DirectFS (acesso direto a arquivos) entra a partir da `release-20261116.0`, e quatro mudanças no systrap (o mecanismo que intercepta chamadas de sistema) estão na `release-20261130.0`. Que elas correspondam à cadeia é inferência: as mensagens não falam em segurança.
- **O caso conhecido supõe um atacante que controla a imagem.** Aqui ele controla só o documento, posição mais fraca. Se a cadeia funciona a partir dela não foi verificado.
- **O runtime não muda a imagem.** Na sondagem, `python:3.13-slim` rodou sob `runsc`, o executável do gVisor, com quase todas as opções do piso, sem `/dev/kvm`. O host não tinha AppArmor, e o conversor de verdade não foi testado.

## Decisão

**Piso obrigatório (A).** O conversor roda com:

- `--network none`, `--read-only` e uma pasta temporária em `tmpfs` com tamanho fixo e `noexec,nosuid,nodev`;
- `--cap-drop ALL`, `--security-opt no-new-privileges` e usuário 65532;
- limite de memória (com o de troca igual), de processador e de processos;
- tempo máximo imposto **de fora** do contêiner;
- seccomp padrão do Docker, nunca `unconfined`;
- nenhum segredo no ambiente, e o documento montado como somente leitura.

**Camada recomendada (B).** A mesma imagem, testada também sob gVisor, com versão exata, soma SHA-512 conferida, nunca anterior à `release-20261130.0` e com `--directfs=false`. Essa última opção reduz superfície; nenhuma fonte lida garante que ela interrompa a cadeia. O trabalho no Actions começa **sem ser obrigatório** e só passa a ser depois de:

1. o `runsc` funcionar como runtime do Docker em `ubuntu-latest`, com AppArmor;
2. o conversor real funcionar sob ele, em tempo aceitável.

**C não entra. D fica documentada** para quem tem KVM, sem teste obrigatório.

**Fronteira e lançador.**

- O conversor é **uma imagem à parte**, sem as dependências do extrator. O estágio 3 pode precisar de rede, e o conversor nunca a tem.
- O reconhecedor de texto roda nessa mesma imagem. A comparação das visões fica na pipe.
- Quem lança o contêiner é um processo **no host**, fora dele. O socket do Docker nunca é montado dentro da pipe.
- O lançador escreve o laudo de rejeição quando o conversor é morto por memória, processos ou tempo. Um contêiner morto não escreve o próprio laudo.

## Consequências

- **A entrega deixa de ser uma imagem só** quando o conversor existir: serão duas imagens e um lançador, chamado pela linha de comando. O [`05-entrega-e-validacao.md`](../05-entrega-e-validacao.md) já previa o contêiner à parte, mas não o lançador. O texto do `02-objetivos.md` sobre a primeira entrega precisa de aceite de quem responde pelo projeto.
- **A imagem não impõe as opções.** Quem usa `docker run` sem elas não tem a proteção. O texto público diz "testado sob gVisor", e nunca "usa gVisor".
- **O teste atual muda quando a pasta temporária entrar.** O `validar_imagem.py` prova a proibição de escrita em `/tmp`, que passará a ser gravável. O teste de rede também aceita qualquer erro, até o de um host sem rota; deve conferir que só existe a interface local.
- **Os dois runtimes não morrem igual.** Na sondagem, ao passar do limite de processos, o programa seguiu em `runc`, o runtime comum do Docker, e o contêiner inteiro terminou em `runsc`. O teste exige rejeição válida nos dois, e não a mesma forma de morrer.
- Os valores dos limites saem do conversor real, e não deste registro.
- As falhas do gVisor não tinham CVE nas fontes vistas, então a ferramenta de auditoria não avisa. A versão precisa de revisão periódica.

## O que o teste com o conversor real mostrou

Medido em 23/12/2026, com a `release-20261221.0` e `--directfs=false`, numa máquina sem AppArmor e com cgroup v1. O trabalho `gvisor` do Actions repete tudo em `ubuntu-latest`.

**As duas condições para o trabalho ser obrigatório foram cumpridas** na [execução 51315794007](https://github.com/deboracastrodev/safe-doc-intake/actions/runs/51315794007): o `runsc` funcionou como runtime do Docker com AppArmor ligado, e os 51 documentos foram aprovados, com o trabalho inteiro em 3 min 10 s. Mesmo assim, a recomendação é **mantê-lo opcional** enquanto a causa das partidas perdidas, descritas abaixo, não for conhecida. Quem decide é quem é dono do repositório.

- **O conversor real funciona, em tempo aceitável.** Um PDF levou 7,4 s e um digitalizado, 7,6 s. No runtime comum, a mesma ordem de grandeza.
- **O gVisor ignora o `nodev` da pasta temporária.** Um dispositivo criado ali, com root e a capacidade `MKNOD`, abriu. No piso, o conversor não tem nenhuma das duas coisas, e a validação prova que ele não consegue criar dispositivo.
- **O relógio de processador de dentro do gVisor não serve para conferir o limite.** Com meio processador, ele contou 0,86, e o host mediu 0,5. A validação passou a medir do host.
- **Cerca de 1% das partidas falha.** O processo do gVisor some entre o "criar" e o "iniciar" do Docker 29.10.1, com vários contêineres partindo juntos: 6 de 785 na versão fixada, 7 na `20261130.0` e 10 na `20261223.0`. No runtime comum, 0 de 785. Tirar a rede do `runsc` não resolveu. A causa no gVisor não foi achada. A pipe responde `CONVERSOR_INDISPONIVEL`, que é falha de infraestrutura, e não do documento. A validação repete essa partida uma vez e imprime quantas repetiu; a pipe não repete. Quem usa gVisor precisa repetir do lado de fora.
- **Ao passar do limite de processos, o contêiner inteiro termina**, como na sondagem.

A versão sobe à mão, com a soma nova, no `ci.yml`. A `release-20261207.2` e as seguintes apertam os filtros de chamadas de sistema do systrap, e por isso a escolhida é mais nova que o mínimo exigido acima.

## Fontes

Lidas em 23/12/2026, no todo ou na parte usada.

- gVisor: [plataformas](https://gvisor.dev/docs/architecture_guide/platforms/), [requisitos](https://gvisor.dev/docs/user_guide/install/), [modelo de segurança](https://gvisor.dev/docs/architecture_guide/security/), [correção do DirectFS](https://github.com/google/gvisor/commit/ef6f56994114a42df0bb3263fed8437e4c305208) e [uma das mudanças do systrap](https://github.com/google/gvisor/commit/f701c9290710daa66fa52631a2bceba1bf8b3491).
- Dangerzone: [contêiner externo](https://raw.githubusercontent.com/freedomofpress/dangerzone/main/dangerzone/isolation_provider/container.py) e [opções do runsc](https://raw.githubusercontent.com/freedomofpress/dangerzone-image/main/src/helpers/entrypoint.py).
- MicroVM: [Firecracker](https://raw.githubusercontent.com/firecracker-microvm/firecracker/main/docs/prod-host-setup.md) e [Kata](https://raw.githubusercontent.com/kata-containers/kata-containers/main/docs/installation.md).
- Docker: [perfil seccomp padrão](https://raw.githubusercontent.com/docker/docs/main/content/manuals/engine/security/seccomp.md).

## O que faria rever

O conversor não funcionar sob `runsc`, e então vale só o piso; ou surgir a exigência de isolamento forte sem instalar nada no host, que reabre a C.
