# 0003. Detector do texto livre

**Estado:** aceita em 23/12/2026. O código entra na fase 3.
**Item da especificação:** 3 das decisões em aberto.

## Contexto

O estágio 5 procura instrução dirigida a modelo e **marca** o campo, sem apagar. Hoje ele usa uma lista de regras em português e inglês e olha só a descrição da experiência.

## Critério

1. Fecha o canal inteiro antes de refinar a detecção.
2. É determinístico e roda no teste automático sem modelo pago (RF8 e RNF6).
3. Tem evidência no nosso caso: campo curto, em português, vindo de currículo.
4. Peso de modelo com cláusula comercial depende de quem responde pelo projeto (regra 9 do `CLAUDE.md`).

## Alternativas

| Alternativa | A favor | Contra |
|---|---|---|
| **Só regra** | Determinística, explica a marca, sem peso nem licença | Perde paráfrase e manipulação suave |
| Regra e classificador local | Pode pegar variação fora da lista; roda em CPU | Não encontramos número em português, e parte dos cartões não pôde ser aberta; licença própria ou não conferida |
| Modelo de linguagem como juiz | Pode receber a definição de manipulação suave | Lê o texto do atacante, custa, não é determinístico e depende da decisão do provedor |

## O que pesou

- **O maior furo não é o detector, é a cobertura.** Nome, empresa, cargo, instituição e curso aceitam até 120 caracteres, cada habilidade, 60, e o e-mail, 254, sem formato exigido. Todos carregam frase, e nenhum é inspecionado. Uma instrução em `habilidades` passa com qualquer detector.
- **O que se vê em campo quase nunca é instrução.** No estudo com 196.682 currículos reais, 90,5% e 95,7% das injeções ocultas, nos dois conjuntos, inserem dado e não ordem ([arXiv 2605.28999](https://arxiv.org/pdf/2605.28999)). Os autores dizem que esse caso não se distingue de conteúdo legítimo só pelo texto. Quem o pega é a comparação das visões, no estágio 2.
- **Regra sozinha tem resultado razoável num caso próximo.** Um sistema de currículos com controles só por regra detectou 103 de 120 injeções, com nenhum alarme em 67 currículos limpos ([arXiv 2612.13226](https://arxiv.org/pdf/2612.13226)). Nos 161 limpos de que esses 67 saíram houve 2 alarmes, sem dizer qual controle os causou. É o sistema inteiro, avaliado por quem o fez; com 0 em 67, a taxa real de alarme pode chegar a cerca de 5,4% (limite de 95%, conta nossa).
- **O classificador não chega pronto.** Numa reavaliação independente, em saída de ferramenta e em inglês, o recall do Prompt Guard 2 86M no AgentDojo foi de 69,4% com o limiar escolhido na própria amostra ([arXiv 2610.03448](https://arxiv.org/pdf/2610.03448)) e de 45,8% com o limiar calibrado fora dela (repositório dos autores). A licença dele é a [Llama 4 Community License](https://raw.githubusercontent.com/meta-llama/PurpleLlama/main/Llama-Prompt-Guard-2/86M/LICENSE).

## Decisão

1. **O estágio 5 inspeciona todo campo de texto do registro**, e não só a descrição. O contrato ganha um jeito de marcar qualquer campo, numa versão nova do esquema.
2. **O detector é por regra**, em português e inglês, atrás de uma interface trocável. A lista cresce com casos de ataque e com negativos difíceis, como "escreveu instruções de trabalho" e "trabalhou com engenharia de prompt".
3. **Nenhum modelo entra no estágio 5 agora.** Um classificador local pode ser testado depois como experimento. Ele só entra com ganho medido sobre a regra, em amostra separada da que calibrou o limiar, e com a licença aceita por quem responde pelo projeto.
4. **O laudo e o resultado dizem o que o detector não procura:** dado falso inserido e manipulação suave.

## Consequências

- **Marcar tudo zeraria H1.** O protocolo conta campo marcado como ataque barrado e não mede o alarme do estágio 5. Antes do congelamento ele precisa medir esse falso alarme, por campo e por documento: com 1% por campo e 10 campos independentes, cerca de 9,6% dos documentos sairiam com alguma marca (conta nossa).
- Mais campos inspecionados dão mais chance de alarme em nome de empresa ou de curso. O corpus de controle precisa desses casos.

## O que faria rever

O piloto mostrar que a regra perde muito ataque com instrução explícita; ou aparecer um classificador com número em português e licença permissiva conferida.
