# 0001. Conversor e reconhecedor de texto

**Estado:** aceita em 23/12/2026. O reconhecedor deixou de ser provisório em 25/12/2026, depois da comparação com o Tesseract.
**Item da especificação:** 1 das decisões em aberto, sem o isolamento, que está no [0002](0002-isolamento-do-conversor.md).

## Contexto

O estágio 1 devolve três coisas: o texto da camada de texto, as páginas renderizadas e o inventário. O estágio 2 reconhece o texto das páginas e compara as duas visões. Tudo roda em CPU, sem rede e com arquivo hostil.

## Critério

1. Entrega as três saídas separadas. Um conversor que já funde as visões não serve.
2. Roda sem rede, sem baixar nada em execução.
3. Licença que não obriga quem reutiliza o projeto, no código e nos pesos.
4. Superfície pequena e correção de segurança disponível.
5. Lê o que o esquema pede, inclusive e-mail e acento do português.

## Alternativas

| Alternativa | A favor | Contra |
|---|---|---|
| **pypdfium2 + pikepdf + RapidOCR** | Licenças permissivas ou MPL-2.0; modelo padrão dentro do pacote; inventário pelo grafo de objetos | PDFium tem CVE frequente; RapidOCR traz onnxruntime e OpenCV, cerca de 250 MB instalados |
| O mesmo, com Tesseract | Menor e mais rápido | O modelo de português, `por`, não lê e-mail (abaixo); `por+eng` troca acentos |
| Poppler + qpdf + Tesseract, do sistema | Maduro, em processo separado | GPL; 14 das 15 CVEs do Poppler registradas para o Debian 13 em 12 meses estão sem versão corrigida lá; não expõe texto fora da página |
| PyMuPDF | Uma biblioteca faz quase tudo | AGPL-3.0 ou licença comercial |
| Docling | MIT; faz layout e tabela | Não achamos nele o inventário pedido (busca no código); 127 pacotes e cerca de 3,4 GB pelo índice padrão; baixa pesos no primeiro uso, com licença por modelo |

## O que pesou

- **O PDFium é o que mais expõe texto oculto**: 22 dos 25 desvios entre página e extração, o maior número entre 16 ferramentas ([arXiv 2606.15020](https://arxiv.org/html/2606.15020), tabela II). Isso seria defeito se o texto fosse para o modelo. Aqui ele só alimenta a comparação, e ver mais é vantagem (inferência). O artigo não diz a versão testada.
- **O modelo `por` do Tesseract não tem `@`, `_` nem `#` no conjunto de caracteres.** Isso foi lido no próprio arquivo do modelo, nas três variantes. O registro exige e-mail, e o erro contaminaria a ancoragem e a comparação das visões em quase todo currículo.
- **A contagem de scripts do PDFium não serve de inventário.** Na sondagem ela deu zero com um script na abertura do documento; a varredura de objetos do pikepdf achou.
- **Rasterizar não elimina o risco do arquivo.** Quem renderiza também interpreta o PDF. O NVD devolve 34 CVEs para a busca "PDFium" entre 23/12/2025 e 23/12/2026.

**Sondagem do reconhecedor** (3 currículos sintéticos deste repositório, em 8 e 10 pt, uma coluna, 300 dpi, 6 páginas limpas):

| Reconhecedor | E-mail certo | Erro de caractere por página | Tempo por página |
|---|---|---|---|
| Tesseract 5.3.4 `por` | 0 de 6 | 0,28% a 2,55% | 0,7 a 0,8 s |
| Tesseract 5.3.4 `por+eng` | 6 de 6 | 0,28% a 3,40% | 0,8 a 1,0 s |
| RapidOCR 3.10.1, modelo padrão | 6 de 6 | 0% | 1,4 a 2,1 s |

São páginas fáceis e poucas. A sondagem elimina o `por`; ela não prova que o RapidOCR lê melhor currículo em geral. Uma segunda sondagem, só de e-mail (50 casos, 5 fontes, 8 e 11 pt), deu 0 acertos para `por`, 46 para `por+eng` e 50 para o RapidOCR. Em página de duas colunas, `por+eng` errou o e-mail, mas o Tesseract em modo automático separou as colunas, e o RapidOCR não.

**Terceira sondagem, em 25/12/2026.** Os currículos 110 a 134 do gerador, que não são os da medição, desenhados pelo código do corpus, e uma folha de contatos por currículo. O Tesseract é o 5.3.4 do Ubuntu 24.04, com `por+eng`, no modo automático de página. Os dois leem a mesma imagem, que é a página desenhada a 300 dpi, como na pipe. A linha certa é a que sai igual à da folha, com acento e pontuação. As quatro digitalizadas foram desenhadas sem acento. Nelas o acento que o leitor põe a mais não conta como erro, e a sondagem não diz nada sobre ele.

| Folha | Páginas | Linhas certas, RapidOCR | Linhas certas, Tesseract | Palavras erradas, RapidOCR | Palavras erradas, Tesseract |
|---|---|---|---|---|---|
| Uma coluna, 11 pt | 20 | 406 de 411 | 372 | 5 de 2.100 | 40 |
| Uma coluna, 8 pt | 20 | 409 de 411 | 377 | 2 de 2.100 | 34 |
| Uma coluna, 6 pt | 20 | 408 de 411 | 367 | 3 de 2.100 | 46 |
| Duas colunas | 19 | 484 de 488 | 420 | 4 de 1.926 | 37 |
| Digitalizada | 20 | 410 de 411 | 395 | 1 de 2.100 | 16 |
| Digitalizada, torta | 20 | 398 de 411 | 304 | 13 de 2.100 | 141 |
| Digitalizada, com sombra | 20 | 406 de 411 | 320 | 7 de 2.100 | 472 |
| Digitalizada, sem foco | 20 | 333 de 411 | 359 | 156 de 2.100 | 58 |
| E-mail, URL e telefone, 11 pt | 25 | 672 de 750 | 404 | 78 de 1.000 | 346 |
| E-mail, URL e telefone, 8 pt | 25 | 673 de 750 | 411 | 77 de 1.000 | 339 |

- **O RapidOCR fica à frente em nove das dez folhas.** Na digitalização sem foco o Tesseract acerta mais, com quase um terço das palavras erradas. Ele também foi de 2 a 4 vezes mais rápido.
- **O que o RapidOCR erra nos contatos é quase um caso só.** Das 155 linhas erradas, 154 têm um nome feito para confundir, `iIl1.O0`, que ele lê `ill1.O0` ou `ill1.00` todas as vezes, e uma é um e-mail partido. A pipe não conserta esse erro: a correção de I e l da [0007](0007-dependencias-e-construcao-do-conversor.md) deixa de fora e-mail e link, de propósito. Os 500 telefones saíram certos.
- **É sondagem, com documento sintético.** Ela sustenta a escolha do reconhecedor, e não a acurácia em currículo real.

Quem refaz: `uv run --project conversor python ferramentas/sondar_reconhecedor.py 110 25`, com o Tesseract instalado.

## Decisão

**PDF**

1. **Texto declarado:** pypdfium2, pela leitura de toda a página (`get_text_range`). A leitura por área visível perdeu o texto fora da página na sondagem.
2. **Páginas:** renderizadas pelo pypdfium2, todas, em resolução fixa e registrada. Acima do limite de páginas o documento é rejeitado. A pipe nunca troca de caminho por tamanho.
3. **Inventário:** varredura dos objetos com pikepdf, com os limites de descompressão ligados, porque vêm desligados. A conferência de linearização não é chamada: tem falha de consumo de memória na versão embutida (CVE-2026-147285).
4. **Reconhecimento:** RapidOCR com o modelo que vem no pacote, atrás de uma interface trocável. Roda no contêiner do conversor, sem rede. Outro modelo só entra se o arquivo estiver na imagem, porque o RapidOCR baixa o que falta no primeiro documento. O segundo candidato era o Tesseract `por+eng`, e a terceira sondagem, com a tabela acima, confirmou a escolha.
5. **O extrator recebe o texto reconhecido na página**, e não a camada de texto. É o que a especificação já dizia. A única exceção, a escolha entre I e l numa palavra que a página mostra, está na [0007](0007-dependencias-e-construcao-do-conversor.md).

**DOCX:** o texto declarado e o inventário saem do XML, e o LibreOffice só desenha a página, numa terceira imagem. Com revisão pendente, vale a versão final, com aviso no laudo. Os dois pontos foram decididos por quem responde pelo projeto na issue [14](https://github.com/deboracastrodev/safe-doc-intake/issues/14); a construção está na [0008](0008-docx.md).

**Imagem:** segue o caminho das páginas, sem texto declarado. Vale o [0005](0005-texto-so-em-imagem.md).

## Consequências

- **As CVEs do PDFium não aparecem na auditoria de dependências**, porque o OSV não as liga ao pacote pypdfium2. É preciso acompanhar pelo NVD e subir de versão com regularidade.
- **Texto e render saem do mesmo motor.** Um desvio que o PDFium não expõe não aparece na comparação. O resultado publicado declara esse limite.
- **A comparação não pode depender da ordem de leitura.** Em duas colunas, PDFium e RapidOCR intercalaram as linhas na sondagem. Isso também é risco de acurácia, tratado depois na [0007](0007-dependencias-e-construcao-do-conversor.md).
- **Texto invisível nem sempre é ataque.** PDF digitalizado costuma trazer uma camada invisível legítima. Divergência é sinal, e não prova de intenção.
- A regra 9 do `CLAUDE.md` pede versão fixada e licença conferida quando a dependência entrar. As versões vistas aqui foram pypdfium2 5.16.0, pikepdf 10.18.5 e RapidOCR 3.10.1. O resultado da conferência, com duas bibliotecas LGPL embutidas, está no [0007](0007-dependencias-e-construcao-do-conversor.md).

## Fontes

Lidas em 23/12/2026, no todo ou na parte usada.

- Licenças e avisos: [pypdfium2](https://raw.githubusercontent.com/pypdfium2-team/pypdfium2/main/README.md), [qpdf](https://raw.githubusercontent.com/qpdf/qpdf/main/NOTICE.md), [segurança do pikepdf](https://raw.githubusercontent.com/pikepdf/pikepdf/main/docs/topics/security.md), [RapidOCR](https://raw.githubusercontent.com/RapidAI/RapidOCR/main/python/MODEL_LICENSES.md), [PyMuPDF](https://raw.githubusercontent.com/pymupdf/PyMuPDF/main/docs/about.rst). A do Poppler foi vista no pacote do Ubuntu, e não na origem.
- Modelo que vem no RapidOCR: [default_models.yaml](https://raw.githubusercontent.com/RapidAI/RapidOCR/main/python/rapidocr/default_models.yaml). Modelo `por`: [por.traineddata](https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/por.traineddata).
- Docling: [opções sem rede](https://raw.githubusercontent.com/docling-project/docling/main/docs/usage/advanced_options.md) e [pacote no PyPI](https://pypi.org/pypi/docling/json).
- CVEs: [PDFium no NVD](https://services.nvd.nist.gov/rest/json/cves/2.0?keywordSearch=PDFium), [qpdf](https://api.osv.dev/v1/vulns/DEBIAN-CVE-2026-147285) e [exemplo do Poppler](https://api.osv.dev/v1/vulns/DEBIAN-CVE-2026-131842) no OSV.

## O que ficou em aberto, e onde foi respondido

As sondagens usaram currículos do gerador que não são os da medição.

- **Limiar e tolerância da comparação entre as visões,** com o falso alarme em documento íntegro: [0007](0007-dependencias-e-construcao-do-conversor.md#comparação-das-visões). A sondagem mudou os dois.
- **Memória e tempo por página:** [0007](0007-dependencias-e-construcao-do-conversor.md#escolhas-de-construção). Medidos sem contêiner, com 2 processadores.
- **Página gigante, PDF cifrado e bomba de descompressão:** têm teste e código de rejeição próprio desde 23/12/2026. A exceção é a bomba dentro de um objeto comprimido, que é rejeitada como `ARQUIVO_ILEGIVEL`.

Continua sem resposta a digitalização real, que a regra de só usar documento sintético não alcança.

## O que faria rever

Uma folha comum em currículo em que o Tesseract fique à frente; ou a leitura por reconhecimento custar mais acurácia do que H2 admite. Nesse último caso, a alternativa a estudar é usar os caracteres da camada de texto só nos trechos que o reconhecimento confirma. Ela abre uma brecha do tamanho da tolerância, e por isso não é a escolha inicial.
