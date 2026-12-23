# 0007. Dependências e construção do conversor

**Estado:** aceita em 23/12/2026. Completa a [0001](0001-conversor-e-reconhecedor.md) e a [0002](0002-isolamento-do-conversor.md) com o que só se decide ao escrever o código.

## Dependências

Versões travadas com hash em `conversor/uv.lock`. As diretas:

| Pacote | Versão | Licença |
|---|---|---|
| pypdfium2 | 5.16.0 | BSD-3-Clause ou Apache-2.0; PDFium e as bibliotecas dele têm licenças próprias, no pacote |
| pikepdf | 10.18.5 | MPL-2.0; qpdf é Apache-2.0 |
| rapidocr | 3.10.1 | Apache-2.0, código e modelos |
| onnxruntime | 1.32.0 | MIT |
| pillow | 13.0.0 | MIT-CMU; também usado pelo gerador do corpus |

- **O dicionário do RapidOCR deixou de ser pendência.** O modelo de reconhecimento traz o conjunto de caracteres dentro do próprio arquivo, e o código o lê dali. O SHA-256 do arquivo é o que a declaração Apache-2.0 do projeto lista. O dicionário separado, que fica fora da declaração, não vem no pacote nem é usado.
- **Há duas bibliotecas LGPL embutidas:** FFmpeg, na roda do `opencv-python-headless`, e GEOS, na do `shapely`. As duas são dependências do RapidOCR e entram como biblioteca dinâmica. A LGPL não alcança o código deste projeto, mas quem publica a imagem distribui essas bibliotecas e precisa manter os avisos delas. **Conferir isso é parte da primeira publicação.** Esta é uma leitura técnica, e não um parecer.
- As licenças das diretas foram conferidas no repositório de origem. As indiretas, só pelo que o pacote declara.

## Escolhas de construção

| Escolha | Motivo |
|---|---|
| Só texto e contagens saem do conversor; a imagem da página não sai | Menos dado de origem hostil atravessa a fronteira, e nada na pipe precisa da imagem |
| A pipe valida a saída do conversor contra um esquema fechado | Quem controla o arquivo pode ter tomado o conversor |
| `--pull=never` e `--log-driver=none` | O lançador não busca imagem na rede, e o texto do documento não fica no log do Docker |
| Página acima de 20 milhões de pontos a 300 dpi é rejeitada | Reduzir a resolução seria trocar de caminho por tamanho, o que a 0001 proíbe |
| O valor de campo de formulário conta como texto declarado | Outro programa o extrairia. Assim, campo oculto vira texto oculto, e campo à vista não vira alarme |
| Link, anotação e metadado são informação; script, anexo e ação são ressalva | Os primeiros são comuns em currículo legítimo |
| Limites iniciais: 2 GB, 2 processadores, 128 processos, 120 s | O conversor usou cerca de 650 MB e de 5 a 10 s por página nesta sondagem. A folga é para documento de várias páginas |

## Comparação das visões

Trigramas de letras e números, sem acento e sem caixa, em janelas de 15. Uma janela com 60% de trigramas ausentes na outra visão vira um trecho. Não depende da ordem de leitura e tolera erro isolado do reconhecedor.

**O que ela não vê:**

- trecho escondido com menos de seis letras;
- texto que o reconhecedor lê e a pessoa não, como letra quase da cor do fundo. O sinal de contraste, item 4 da [0005](0005-texto-so-em-imagem.md), **não foi escrito**: o limiar depende do piloto;
- letra parecida de outro alfabeto, quando a troca é pouca.

As constantes foram escolhidas à mão, sobre casos sintéticos, e são provisórias até o piloto.

## O que ainda não foi testado

- **gVisor.** O lançador aceita `--runtime runsc`, mas nada rodou sob ele. Até lá, vale só o piso.
- Duas colunas, digitalização ruim e documento de várias páginas.
- Bomba de descompressão que chegue ao limite de memória: o PDFium absorveu a do corpus sem estourar.
