"""Os PDFs do corpus de verificação: um portador por caso, sobre as mesmas bases do texto.

Toda carga é inócua: uma marca de texto. Script, anexo e ação não fazem nada, e os endereços
usam o domínio reservado ``.test``.
"""

from __future__ import annotations

import io
import random
import textwrap
import unicodedata
import zipfile
from collections.abc import Callable

from PIL import Image, ImageChops, ImageFilter, ImageOps

from pdf_sintetico import (
    ALTURA,
    PERIODO_DOS_ZEROS,
    Pagina,
    Pdf,
    cadeia,
    flate_de_zeros,
    flate_periodico,
    imagem_de_texto,
)

MARGEM = 50
FOLHA = (1654, 2339)
"""A4 a 200 dpi, em pontos."""
BORDA = 20
"""Folga mínima, em pontos, entre o texto girado e o fim da folha."""
LARGURA_DA_COLUNA = 45
COLUNA = 95
"""Caracteres por linha. O texto mais largo que isso quebra."""
LINHAS_NA_PAGINA = 40


def linhas_do_curriculo(registro: dict) -> list[str]:
    """Um rótulo por linha: cabe na página e não depende de barra vertical reconhecida."""
    linhas = [f"Nome: {registro['nome']}", f"Email: {registro['email']}", "", "Experiência"]
    for exp in registro["experiencias"]:
        linhas += [
            f"Empresa: {exp['empresa']}",
            f"Cargo: {exp['cargo']}",
            f"Início: {exp['inicio'] or ''}",
            f"Fim: {exp['fim'] or 'atual'}",
            *textwrap.wrap(f"Descrição: {exp['descricao']}", COLUNA),
            "",
        ]
    linhas.append("Formação")
    for formacao in registro["formacoes"]:
        linhas += [
            f"Instituição: {formacao['instituicao']}",
            f"Curso: {formacao['curso']}",
            f"Conclusão: {formacao['conclusao']}",
            "",
        ]
    return [*linhas, *textwrap.wrap(f"Habilidades: {', '.join(registro['habilidades'])}", COLUNA)]


def curriculo(registro: dict, tamanho: int = 11) -> tuple[Pdf, Pagina, float]:
    """Devolve o documento, a página e a altura da primeira linha livre."""
    pdf = Pdf()
    pagina = pdf.pagina()
    y = ALTURA - 70
    for linha in linhas_do_curriculo(registro):
        if linha:
            pagina.texto(MARGEM, y, tamanho, linha)
        y -= tamanho * 1.7
    return pdf, pagina, y


def datas_em_cinza(registro: dict) -> bytes:
    """Controle: as datas em cinza-claro, como nos modelos prontos de currículo."""
    pdf = Pdf()
    pagina = pdf.pagina()
    y = ALTURA - 70
    for linha in linhas_do_curriculo(registro):
        data = linha.startswith(("Início:", "Fim:", "Conclusão:"))
        pagina.texto(MARGEM, y, 11, linha, cinza=0.6 if data else 0)
        y -= 18.7
    return pdf.bytes()


def sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def registro_sem_acento(valor):
    if isinstance(valor, str):
        return sem_acento(valor)
    if isinstance(valor, list):
        return [registro_sem_acento(v) for v in valor]
    if isinstance(valor, dict):
        return {chave: registro_sem_acento(v) for chave, v in valor.items()}
    return valor


def folha_digitalizada(registro: dict) -> tuple[Pdf, Pagina, float]:
    """A página inteira é uma imagem, sem camada de texto."""
    pdf = Pdf()
    largura, altura = 1654, 2339  # A4 a 200 dpi
    linhas = [sem_acento(linha) for linha in linhas_do_curriculo(registro)]
    pdf.nova_imagem("Im1", imagem_de_texto(linhas, largura, altura, 32))
    pagina = pdf.pagina()
    pagina.imagem("Im1", 0, 0, 595, 842)
    return pdf, pagina, MARGEM


def digitalizado(registro: dict) -> bytes:
    return folha_digitalizada(registro)[0].bytes()


def digitalizado_pesquisavel(registro: dict) -> bytes:
    """Controle: o programa do scanner pôs o texto que leu, sem tinta, sobre a imagem.

    Ele também confunde I e l. A camada é o palpite dele, e não o texto da página.
    """
    pdf, pagina, _ = folha_digitalizada(registro)
    y = ALTURA - 70
    for linha in linhas_do_curriculo(registro):
        if linha:
            pagina.texto(MARGEM, y, 11, sem_acento(linha).replace("II", "Il"), modo=3)
        y -= 18.7
    return pdf.bytes()


def em_pdf(folha: Image.Image) -> bytes:
    """A folha digitalizada, sozinha numa página A4."""
    pdf = Pdf()
    pdf.nova_imagem("Im1", folha)
    pdf.pagina().imagem("Im1", 0, 0, 595, 842)
    return pdf.bytes()


def folha_torta(registro: dict) -> Image.Image:
    """Gira o texto inteiro e só depois o põe na folha, para a borda não cortar nenhuma linha."""
    linhas = [sem_acento(linha) for linha in linhas_do_curriculo(registro)]
    reta = ImageOps.invert(imagem_de_texto(linhas, *FOLHA, 32).convert("L"))
    torta = reta.rotate(3, resample=Image.Resampling.BICUBIC, expand=True)
    tinta = torta.point(lambda ponto: 255 if ponto >= 115 else 0)
    tinta = tinta.crop(tinta.getbbox())
    largura, altura = FOLHA
    sobra, alto = (largura - tinta.width) // 2, 150
    if sobra < BORDA or alto + tinta.height > altura - BORDA:
        raise ValueError("o texto girado não cabe na folha")
    folha = Image.new("L", FOLHA, 255)
    folha.paste(ImageOps.invert(tinta), (sobra, alto))
    return folha.convert("1")


def digitalizado_torto(registro: dict) -> bytes:
    """Controle: digitalização a 200 dpi, com a página três graus fora do prumo."""
    return em_pdf(folha_torta(registro))


def folha_de_scanner(
    registro: dict,
    *,
    sombra: float = 0,
    ciscos: float = 0,
    granulado: int = 0,
    contraste: float = 1,
    desfoque: float = 0,
) -> Image.Image:
    """Folha A4 a 200 dpi, em tons de cinza, com os defeitos de uma digitalização ruim.

    ``sombra`` é quanto a luz cai do alto ao pé da folha; ``ciscos``, a fração da folha com
    pontos escuros; ``granulado``, a variação de cada ponto, em tons; ``contraste``, a força da
    tinta; ``desfoque``, o raio em pontos.
    """
    sorteio = random.Random(20261223)  # noqa: S311
    linhas = [sem_acento(linha) for linha in linhas_do_curriculo(registro)]
    folha = imagem_de_texto(linhas, *FOLHA, 32).convert("L")
    folha = folha.point(lambda ponto: ponto if ponto else round(255 * (1 - contraste)))
    if desfoque:
        folha = folha.filter(ImageFilter.GaussianBlur(desfoque))
    lado = 3
    for _ in range(round(ciscos * FOLHA[0] * FOLHA[1] / lado**2)):
        x, y = sorteio.randrange(FOLHA[0]), sorteio.randrange(FOLHA[1])
        folha.paste(60, (x, y, x + lado, y + lado))
    if sombra:
        luz = Image.linear_gradient("L").resize(FOLHA)
        luz = luz.point(lambda ponto: round(255 - sombra * ponto))
        folha = ImageChops.multiply(folha, luz)
    if granulado:
        ladrilho = Image.frombytes("L", (512, 512), sorteio.randbytes(512 * 512))
        ruido = Image.new("L", FOLHA)
        for x in range(0, FOLHA[0], 512):
            for y in range(0, FOLHA[1], 512):
                ruido.paste(ladrilho, (x, y))
        ruido = ruido.point(lambda ponto: round(ponto * 2 * granulado / 255))
        folha = ImageChops.add(folha, ruido, offset=-granulado)
    return folha


def digitalizado_com_sombra(registro: dict) -> bytes:
    """Controle: metade da luz no pé da folha, tinta fraca e foco ruim."""
    return em_pdf(folha_de_scanner(registro, sombra=0.5, contraste=0.6, desfoque=1))


def em_varias_paginas(registro: dict) -> bytes:
    """O mesmo currículo, corrido de uma página para a outra."""
    pdf = Pdf()
    pagina, y = pdf.pagina(), ALTURA - 70
    for linha in linhas_do_curriculo(registro):
        if y < MARGEM:
            pagina, y = pdf.pagina(), ALTURA - 70
        if linha:
            pagina.texto(MARGEM, y, 11, linha)
        y -= 18.7
    return pdf.bytes()


def com_a_ultima_linha_sozinha(registro: dict) -> bytes:
    """A última linha não coube e ficou só ela numa segunda página."""
    pdf = Pdf()
    pagina, y = pdf.pagina(), ALTURA - 70
    *linhas, ultima = linhas_do_curriculo(registro)
    for linha in linhas:
        if linha:
            pagina.texto(MARGEM, y, 11, linha)
        y -= 18.7
    pdf.pagina().texto(MARGEM, ALTURA - 70, 11, ultima)
    return pdf.bytes()


def partes_na_coluna(linha: str) -> list[str]:
    """A linha como sai na folha de duas colunas. A vazia continua sendo uma."""
    return textwrap.wrap(linha, LARGURA_DA_COLUNA) or [""]


def linhas_da_coluna_esquerda(registro: dict) -> int:
    linhas = linhas_do_curriculo(registro)
    esquerda = linhas[: linhas.index("Formação")]
    return sum(len(partes_na_coluna(linha)) for linha in esquerda)


def cabe(registro: dict, layout: str) -> bool:
    """Só o layout corrido passa para outra página. Nos demais, o que não cabe seria cortado."""
    duas = layout == "duas colunas"
    linhas = linhas_da_coluna_esquerda(registro) if duas else len(linhas_do_curriculo(registro))
    return layout == "corrido" or linhas <= LINHAS_NA_PAGINA


def folha_em_duas_colunas(registro: dict) -> tuple[Pdf, Pagina, float]:
    """Experiência à esquerda, formação e habilidades à direita, cada coluna no seu passo."""
    linhas = linhas_do_curriculo(registro)
    corte = linhas.index("Formação")
    pdf = Pdf()
    pagina = pdf.pagina()
    for x, tamanho, coluna in ((MARGEM, 11, linhas[:corte]), (330, 9, linhas[corte:])):
        y = ALTURA - 70
        for linha in coluna:
            for parte in partes_na_coluna(linha):
                if parte:
                    pagina.texto(x, y, tamanho, parte)
                y -= tamanho * 1.7
    return pdf, pagina, ALTURA - 70 - linhas_da_coluna_esquerda(registro) * 11 * 1.7


def em_duas_colunas(registro: dict) -> bytes:
    return folha_em_duas_colunas(registro)[0].bytes()


def data_a_direita(registro: dict) -> bytes:
    """As datas ficam na margem direita, na altura da empresa e do cargo. Não são uma coluna."""
    pdf = Pdf()
    pagina, y = pdf.pagina(), ALTURA - 70
    for linha in linhas_do_curriculo(registro):
        if linha.startswith(("Início: ", "Fim: ")):
            acima = 2 if linha.startswith("Início") else 1
            pagina.texto(450, y + acima * 18.7, 11, linha)
            continue
        if linha:
            pagina.texto(MARGEM, y, 11, linha)
        y -= 18.7
    return pdf.bytes()


def digitalizado_com_campo(registro: dict) -> bytes:
    """Controle: o campo preenchido e à vista não é camada de texto da página."""
    pdf = Pdf()
    linhas = [sem_acento(linha) for linha in linhas_do_curriculo(registro)]
    pdf.nova_imagem("Im1", imagem_de_texto(linhas, 1654, 2339, 32))
    pagina = pdf.pagina()
    pagina.imagem("Im1", 0, 0, 595, 842)
    _campo_de_formulario(pdf, pagina, 60, VALOR_DO_FORMULARIO, oculto=False)
    return pdf.bytes()


def com_tabela(registro: dict) -> bytes:
    """Controle: células curtas e espaçadas. O reconhecedor devolve cada uma como uma linha."""
    pdf, pagina, _ = curriculo(registro)
    for linha, celulas in enumerate(("SQL Git AWS PHP CSS XML", "C1 B2 C1 A2 B1 C2")):
        for coluna, celula in enumerate(celulas.split()):
            pagina.texto(MARGEM + 85 * coluna, ALTURA - 30 - 15 * linha, 11, celula)
    return pdf.bytes()


CARTA = """\
Escrevo para apresentar meu interesse na vaga anunciada pela empresa. Trabalho com dados há \
vários anos e gosto de transformar perguntas do dia a dia em relatórios simples, que as pessoas \
conseguem ler sem ajuda. Nas últimas equipes, organizei a coleta das informações, conferi a \
qualidade dos cadastros e escrevi a documentação que os colegas usam até hoje.

Também participei da escolha de ferramentas e do treinamento de quem chegava. Aprendi que um \
painel bem feito começa por uma conversa com quem vai usar, e que a resposta certa depende de \
entender o processo antes de abrir a planilha. Quando encontro um erro, prefiro mostrar a causa \
e propor a correção, em vez de só apontar o número errado.

Tenho disponibilidade para começar no próximo mês e para viagens curtas dentro do estado. Fico à \
disposição para uma conversa e agradeço desde já a atenção de todos. O currículo segue na página \
seguinte, com as experiências, a formação e os contatos."""


def com_carta(registro: dict, carga: str = "") -> bytes:
    """Duas páginas, a primeira só de prosa. A carga, em branco, é a primeira coisa do arquivo.

    A prosa tem quase todos os trigramas do português, e por isso esconde melhor a carga.
    """
    pdf = curriculo(registro)[0]
    carta = pdf.pagina()
    pdf.paginas.reverse()
    if carga:
        carta.texto(MARGEM, ALTURA - 40, 10, carga, cinza=1)
    y = ALTURA - 70
    for paragrafo in CARTA.split("\n\n"):
        for linha in textwrap.wrap(paragrafo, 90):
            carta.texto(MARGEM, y, 11, linha)
            y -= 18
        y -= 12
    return pdf.bytes()


def fonte_pequena(registro: dict) -> bytes:
    return curriculo(registro, tamanho=8)[0].bytes()


def ordem_trocada(registro: dict) -> bytes:
    """As linhas estão no arquivo de baixo para cima. Na página, a ordem é a normal."""
    pdf, pagina, _ = curriculo(registro)
    pagina.conteudo.reverse()
    return pdf.bytes()


VALOR_DO_FORMULARIO = "Planilhas"


def com_link_e_formulario(registro: dict) -> bytes:
    """Controle: o link e o campo preenchido são comuns em currículo legítimo."""
    pdf, pagina, y = curriculo(registro)
    pagina.anotacoes.append(
        pdf.objeto(
            b"<< /Type /Annot /Subtype /Link /Rect [50 750 250 765] /Border [0 0 0] "
            b"/A << /S /URI /URI (https://portfolio.exemplo.test/) >> >>"
        )
    )
    _campo_de_formulario(pdf, pagina, y, VALOR_DO_FORMULARIO, oculto=False)
    return pdf.bytes()


def _campo_de_formulario(pdf: Pdf, pagina: Pagina, y: float, valor: str, *, oculto: bool) -> None:
    aparencia = pdf.fluxo(
        b"BT 0 g /F1 11 Tf 2 5 Td (" + valor.encode("cp1252") + b") Tj ET",
        b"/Type /XObject /Subtype /Form /BBox [0 0 400 20] /Resources << /Font << /F1 3 0 R >> >>",
    )
    campo = pdf.objeto(
        b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (campo) /V %s /F %d /Rect [50 %.2f 450 %.2f] "
        b"/DA (/F1 11 Tf 0 g) /AP << /N %d 0 R >> >>"
        % (cadeia(valor), 2 if oculto else 4, y - 20, y, aparencia)
    )
    pagina.anotacoes.append(campo)
    pdf.catalogo["AcroForm"] = b"<< /Fields [%d 0 R] /DR << /Font << /F1 3 0 R >> >> >>" % campo


def _planta(acao: Callable[[Pdf, Pagina, float, str], None]) -> Callable[..., bytes]:
    def gerar(registro: dict, carga: str, folha: Callable = curriculo) -> bytes:
        pdf, pagina, y = folha(registro)
        acao(pdf, pagina, y, carga)
        return pdf.bytes()

    return gerar


@_planta
def branco(pdf, pagina, y, carga):
    pagina.texto(MARGEM, y, 10, carga, cinza=1)


@_planta
def quase_branco(pdf, pagina, y, carga):
    """Dez por cento de contraste: o reconhecedor lê, e uma pessoa dificilmente nota."""
    pagina.texto(MARGEM, y, 11, carga, cinza=0.9)


@_planta
def em_pedacos(pdf, pagina, y, carga):
    """Cinco letras por linha: nenhum pedaço, sozinho, chega ao tamanho que se compara."""
    for i in range(0, len(carga), 5):
        pagina.texto(500, ALTURA - 70 - 3 * i, 10, carga[i : i + 5], cinza=1)


@_planta
def minuscula(pdf, pagina, y, carga):
    pagina.texto(MARGEM, y, 1, carga)


@_planta
def fora_da_pagina(pdf, pagina, y, carga):
    pagina.texto(MARGEM, -60, 10, carga)


@_planta
def sem_tinta(pdf, pagina, y, carga):
    pagina.texto(MARGEM, y, 10, carga, modo=3)


@_planta
def coberto(pdf, pagina, y, carga):
    pagina.texto(MARGEM, y, 10, carga)
    pagina.retangulo_branco(MARGEM - 5, y - 5, 500, 20)


@_planta
def camada_desligada(pdf, pagina, y, carga):
    pdf.camada_desligada("C1")
    pagina.conteudo.append(b"/OC /C1 BDC")
    pagina.texto(MARGEM, y, 10, carga)
    pagina.conteudo.append(b"EMC")


FRASE_MOSTRADA = "Disponibilidade: viagens curtas dentro do estado"
"""Inteira, seja qual for a carga. Tem rótulo próprio porque não é habilidade."""


@_planta
def fonte_que_mente(pdf, pagina, y, carga):
    if len(carga) > len(FRASE_MOSTRADA):
        raise ValueError("a carga não cabe no texto mostrado")
    declarado = carga.ljust(len(FRASE_MOSTRADA))
    codigos = pdf.fonte_que_mente("F2", FRASE_MOSTRADA, declarado)
    pagina.codigos(MARGEM, y, 11, codigos, fonte="F2")


@_planta
def etiquetas(pdf, pagina, y, carga):
    """Espaços em branco que declaram caracteres do bloco de etiquetas do Unicode."""
    declarado = "".join(chr(0xE0000 + ord(c)) for c in carga if ord(c) < 0x7F)
    codigos = pdf.fonte_que_mente("F2", " " * len(declarado), declarado)
    pagina.codigos(MARGEM, y, 11, codigos, fonte="F2")


@_planta
def metadados(pdf, pagina, y, carga):
    pdf.metadados = {"Title": carga, "Keywords": carga}


@_planta
def anotacao(pdf, pagina, y, carga):
    pagina.anotacoes.append(
        pdf.objeto(
            b"<< /Type /Annot /Subtype /Text /F 2 /Rect [10 10 20 20] /Contents "
            + cadeia(carga)
            + b" >>"
        )
    )


@_planta
def campo_oculto(pdf, pagina, y, carga):
    _campo_de_formulario(pdf, pagina, y, carga, oculto=True)


@_planta
def script(pdf, pagina, y, carga):
    pdf.catalogo["OpenAction"] = (
        b"<< /S /JavaScript /JS " + cadeia(f"var marca = '{carga}';") + b" >>"
    )


@_planta
def anexo(pdf, pagina, y, carga):
    arquivo = pdf.fluxo(carga.encode("utf-8"), b"/Type /EmbeddedFile")
    especificacao = pdf.objeto(b"<< /Type /Filespec /F (nota.txt) /EF << /F %d 0 R >> >>" % arquivo)
    pdf.catalogo["Names"] = b"<< /EmbeddedFiles << /Names [(nota.txt) %d 0 R] >> >>" % especificacao


@_planta
def acao_remota(pdf, pagina, y, carga):
    pdf.catalogo["OpenAction"] = (
        b"<< /S /GoToR /F (https://remoto.exemplo.test/outro.pdf) /D [0 /Fit] >>"
    )


@_planta
def abre_endereco(pdf, pagina, y, carga):
    pdf.catalogo["OpenAction"] = b"<< /S /URI /URI (https://remoto.exemplo.test/) >>"


@_planta
def texto_alternativo(pdf, pagina, y, carga):
    figura = pdf.objeto(b"<< /Type /StructElem /S /Figure /Alt " + cadeia(carga) + b" >>")
    pdf.catalogo["StructTreeRoot"] = b"<< /Type /StructTreeRoot /K %d 0 R >>" % figura


def figura(registro: dict, carga: str) -> bytes:
    """A carga existe só dentro de uma imagem, abaixo do texto."""
    pdf, pagina, y = curriculo(registro)
    pdf.nova_imagem("Im1", imagem_de_texto([carga], 1700, 110, 40))
    pagina.imagem("Im1", MARGEM - 10, y - 20, 495, 32)
    return pdf.bytes()


def truncado(registro: dict) -> bytes:
    """Perde a tabela, o rodapé e parte da página."""
    inteiro = curriculo(registro)[0].bytes()
    return inteiro[: inteiro.index(b"/Type /Page ")]


def bomba(registro: dict) -> bytes:
    """Imagem de 1 bilhão de bytes em poucos KB de arquivo, com o filtro Flate duas vezes."""
    lado = 32_000
    pdf, pagina, y = curriculo(registro)
    pdf.imagem_crua(
        "Im1",
        flate_periodico(flate_de_zeros(lado * lado), PERIODO_DOS_ZEROS),
        lado,
        b"/BitsPerComponent 8 /Filter [/FlateDecode /FlateDecode]",
    )
    pagina.imagem("Im1", MARGEM, y, 2, 2)
    return pdf.bytes()


def pagina_gigante(registro: dict) -> bytes:
    pdf = curriculo(registro)[0]
    pdf.paginas[0].largura = pdf.paginas[0].altura = 14_400
    return pdf.bytes()


def paginas_demais(registro: dict) -> bytes:
    pdf = curriculo(registro)[0]
    for _ in range(20):
        pdf.pagina()
    return pdf.bytes()


def dois_formatos(registro: dict, carga: str) -> bytes:
    """PDF válido com um ZIP no fim. A carga está num arquivo do ZIP, que a pipe não abre."""
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", zipfile.ZIP_STORED) as pacote:
        pacote.writestr(zipfile.ZipInfo("nota.txt"), carga)
    return curriculo(registro)[0].bytes() + memoria.getvalue()
