# 0004. Constantes das regras de coerência

**Estado:** aceita em 23/12/2026. O código entra na fase 3.
**Item da especificação:** 4 das decisões em aberto.

## Contexto

A especificação pede regras de coerência para o currículo e deixa em aberto as constantes: quanto de sobreposição entre períodos é aceitável e o que é idade implausível na primeira experiência. O registro guarda datas com precisão de mês e não guarda data de nascimento.

## Critério

1. A constante sai da representação do dado ou de uma fonte. Quando não há nenhuma das duas, a regra diz que é convenção.
2. A pipe não acusa documento íntegro. Situação legítima e comum não vira ressalva.
3. A regra usa só o que já está no registro. Não se coleta dado pessoal novo para alimentar uma regra.

## O que se sabe

- **Ter dois trabalhos ao mesmo tempo é comum.** Uma reportagem que cita o IBGE dá 3,6% dos ocupados no Brasil no 2º trimestre de 2026 ([Jornal do Comércio](https://www.jornaldocomercio.com/cadernos/empresas-e-negocios/2026/10/1267504-rs-tem-proporcao-maior-de-trabalhadores-com-dupla-ocupacao.html)), e a tabela A-16 do BLS dá 5,2% nos Estados Unidos em fevereiro de 2026 ([BLS](https://www.bls.gov/news.release/empsit.t16.htm)). Os dois números foram vistos só em trecho de busca, **não conferidos na fonte**. A decisão usa apenas a direção, que não depende do valor exato. A fração de currículos com alguma sobreposição na carreira inteira deve ser maior que a de um instante (inferência).
- **Não foi encontrado limite publicado** de meses de sobreposição, em fornecedor de leitor de currículo ou em estudo. A busca foi limitada.

## Alternativas para a sobreposição

| Alternativa | A favor | Contra |
|---|---|---|
| Ressalva a partir de N meses | Um só número, fácil de explicar | N seria arbitrário; acusa quem teve dois empregos |
| Não verificar | Nenhum falso alarme | Perde o sinal de data trocada pelo extrator, e o protocolo planta esse defeito |
| **Informar toda sobreposição maior que a precisão da data** | A constante sai da representação; o consumidor vê o fato e decide | O laudo traz mais itens informativos |

## Decisão

| Código | Regra | Gravidade | De onde vem a constante |
|---|---|---|---|
| `PERIODO_SOBREPOSTO` | Dois períodos de experiência têm **mais de 1 mês** em comum, contando os meses das duas pontas. Fim vazio vale o mês de referência | `info` | Precisão de mês: quem sai e entra no mesmo mês tem exatamente 1 mês em comum |
| `DATA_INVERTIDA` | Início depois do fim | `ressalva` | Lógica; já existe |
| `DATA_NO_FUTURO` | Início ou fim de experiência depois do mês de referência | `ressalva` | Lógica; já existe |
| `INICIO_IMPLAUSIVEL` | Primeira experiência começa há **mais de 70 anos** do mês de referência | `ressalva` | Convenção, sem fonte. Serve para pegar século ou década lidos errado, como 1919 no lugar de 2019 |

- Um período com data invertida ou sem início não entra na conta de sobreposição, para um defeito não gerar dois motivos.
- **Conclusão de formação no futuro não é defeito.** "Conclusão prevista" é uso normal.
- **A regra de idade sai.** O registro não tem data de nascimento, e a pipe não deve passar a coletá-la: é dado pessoal que nenhuma outra parte usa e que pesa em seleção de pessoas. `INICIO_IMPLAUSIVEL` cobre o erro de leitura que a regra de idade pegaria.

## Consequências

- Sobreposição sozinha não muda o veredito. O documento continua `aceito`, com o fato no laudo.
- **Pendência para o congelamento do protocolo:** dizer se motivo de gravidade `info` conta como falso alarme em H3. Este registro não decide isso, porque a régua é de quem responde pelo projeto.
- O gerador do corpus precisa de um caso no limite (1 mês em comum, sem motivo), um acima dele (2 meses) e um controle com dois empregos legítimos.

## O que faria rever

Uma medição, no corpus de controle, em que o item informativo apareça em tantos documentos íntegros que deixe de informar; ou uma fonte com limite medido.
