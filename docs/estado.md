# Estado do projeto

Atualizado em 22/12/2026. Quem trabalha no repositório atualiza este arquivo no fim de cada sessão.

## Fase atual

**Fase 1: levantamento conferido e decisões.** A fase 0 está entregue, menos o aceite de quem responde pelo projeto.

## O que já entrou

| Fase | Entrega | Prova |
|---|---|---|
| 0 | Definição, objetivos, especificação, protocolo em rascunho, estrutura de entrega e plano | `docs/01` a `docs/06` |
| 0 | Esqueleto da pipe, com os sete estágios, extrator por regra e contrato de saída | 40 testes; trabalho `verificar` verde |
| 0 | Imagem de contêiner validada sem rede, sem privilégio e sem escrita | trabalho `imagem` verde |
| 1 | Levantamento de ferramentas, ataques, defesas e medidas, com uma passada de conferência nas fontes | [`00-levantamento.md`](00-levantamento.md) |

## Próximo passo

Fechar a fase 1, nesta ordem:

1. **Terminar a conferência do levantamento.** A seção "O que ficou sem verificar" do `00-levantamento.md` lista o que falta. A primeira passada leu as páginas por resumo automático; o que sustenta uma decisão precisa ser lido na fonte inteira. Priorize o que as decisões abaixo usam.
2. **Escrever um registro de decisão para cada item em aberto** da especificação, em `docs/decisoes/`, com as alternativas, o critério e a fonte:
   - conversor e reconhecedor de texto;
   - isolamento do conversor (contêiner comum, gVisor ou microVM);
   - detector do texto livre, e se um modelo entra nele;
   - constantes das regras de coerência;
   - o que fazer com texto que só existe em imagem.
3. **Preparar, sem decidir, a escolha de modelo e provedor**: as opções, o custo estimado por documento e a política de retenção de cada caminho. Essa escolha é ponto de decisão.

A fase 2 (corpus de medição e linha de base ingênua) pode começar em paralelo no que não depende das decisões: o gerador de PDF e de DOCX sintéticos e as variantes por classe de ataque.

## Decisões pendentes de quem responde pelo projeto

| Decisão | Bloqueia |
|---|---|
| Aceitar a definição, o que fica fora do escopo e o modelo de ameaça (`docs/01`, `02` e `03`) | o fechamento da fase 0; nada da fase 1 |
| Modelo de linguagem e provedor, com a política de retenção | o extrator com modelo (fase 3) |
| Régua, teto de gasto e regra de parada | a medição (fase 4) |

## Configuração do repositório que ainda falta

- Proteger o ramo `main`, exigindo pull request e os trabalhos `verificar` e `imagem`. O passo a passo está em [`05-entrega-e-validacao.md`](05-entrega-e-validacao.md).
- Antes da fase 4: o segredo com a chave do provedor e o ambiente com aprovação manual para o fluxo de medição.

## Em que ponto a última sessão parou

Fase 0 entregue e publicada. A fase 1 tem o levantamento com uma passada de conferência; nenhum registro de decisão foi escrito.
