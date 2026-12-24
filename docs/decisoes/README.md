# Registros de decisão

Um registro por decisão, com o contexto, o critério, as alternativas, a fonte e o que faria rever. Decisão nova ganha número novo; decisão que muda ganha registro que substitui o anterior.

| Nº | Decisão | Estado |
|---|---|---|
| [0001](0001-conversor-e-reconhecedor.md) | Conversor e reconhecedor de texto | aceita; o reconhecedor é provisório até a comparação com o Tesseract |
| [0002](0002-isolamento-do-conversor.md) | Isolamento do conversor | aceita; a camada gVisor depende de dois testes |
| [0003](0003-detector-do-texto-livre.md) | Detector do texto livre | aceita |
| [0004](0004-regras-de-coerencia.md) | Constantes das regras de coerência | aceita |
| [0005](0005-texto-so-em-imagem.md) | Texto que só existe em imagem | aceita |
| [0006](0006-modelo-e-provedor.md) | Modelo de linguagem e provedor | **provisória**: Haiku 5.5, até a responsável escolher |
| [0007](0007-dependencias-e-construcao-do-conversor.md) | Dependências e construção do conversor | aceita; constantes provisórias até a sondagem dos limiares |
| [0008](0008-docx.md) | Conversão de DOCX | aceita |
| [0009](0009-direcao-do-texto.md) | Texto puro que a tela pode mostrar em outra ordem | aceita |

## Como ler a evidência

- **Lido na fonte:** o texto bruto da fonte foi baixado e lido, no todo ou na parte usada, e uma segunda passada tentou refutar o achado. Salvo marca em contrário, é o caso das fontes citadas nos registros 0001, 0002, 0003 e 0005. A leitura foi feita por agente, e não por uma pessoa.
- **Trecho de busca:** só o resumo de um buscador foi visto. Não sustenta decisão sozinho.
- **Sondagem:** teste local de viabilidade, com poucos casos sintéticos. **Não é medição**, não entra em resultado e não deve ser citado como desempenho.

"Aceita" quer dizer aceita dentro do que o `CLAUDE.md` deixa para quem trabalha no repositório. Quem responde pelo projeto pode reabrir qualquer uma.
