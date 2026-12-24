"""As duas visões de cada página: o texto que o arquivo declara e o que a pessoa vê."""

from __future__ import annotations

import io
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import metadata
from typing import NamedTuple

import numpy
import pikepdf
import pypdfium2
from PIL import ExifTags, Image, ImageOps
from pypdfium2 import raw as pdfium

from . import Rejeitado, descompressao, docx, pacote, testemunha
from .inventario import ITENS, inventariar, textos_fora_da_camada
from .reconhecedor import Leitura, Reconhecedor

RESOLUCAO = 300
_ESCALA = RESOLUCAO / 72
MAXIMO_DE_PAGINAS = 10
MAXIMO_DE_PONTOS = 20_000_000
"""Por página. A3 a 300 dpi tem 17,4 milhões."""

MAXIMO_DE_CARACTERES = 200_000
"""No documento inteiro. O mesmo teto da pipe."""

MAXIMO_DE_CAMPOS = 2000

_EXIF_COM_TEXTO = {
    ExifTags.Base.Artist,
    ExifTags.Base.Copyright,
    ExifTags.Base.DocumentName,
    ExifTags.Base.ImageDescription,
    ExifTags.Base.XPAuthor,
    ExifTags.Base.XPComment,
    ExifTags.Base.XPKeywords,
    ExifTags.Base.XPSubject,
    ExifTags.Base.XPTitle,
}


def _versoes() -> dict[str, str]:
    return {
        "conversor": metadata.version("safe-doc-conversor"),
        "pdfium": f"pypdfium2 {metadata.version('pypdfium2')}",
        "reconhecedor": Reconhecedor.versao,
    }


def _abrir(caminho: str) -> tuple[bytes, int, dict[str, int], list[str]]:
    """Lê com pikepdf e regrava. Devolve o arquivo regravado, as páginas, o inventário e os campos.

    O PDFium recebe o arquivo regravado, e não o original. Os dois programas consertam um arquivo
    quebrado de jeitos diferentes, e o inventário descreveria um documento que não é o da página.
    """
    try:
        with pikepdf.open(caminho) as pdf:
            descompressao.conferir(pdf)
            inventario = inventariar(pdf)
            campos = textos_fora_da_camada(pdf)
            regravado = io.BytesIO()
            pdf.save(
                regravado,
                compress_streams=False,
                stream_decode_level=pikepdf.StreamDecodeLevel.none,
                object_stream_mode=pikepdf.ObjectStreamMode.disable,
            )
            return regravado.getvalue(), len(pdf.pages), inventario, campos
    except pikepdf.PasswordError:
        raise Rejeitado("ARQUIVO_CIFRADO") from None
    except (pikepdf.PdfError, RuntimeError) as erro:
        excedeu = descompressao.passou_da_memoria(erro)
        raise Rejeitado("DESCOMPRESSAO_EXCEDIDA" if excedeu else "ARQUIVO_ILEGIVEL") from None


_SEM_TINTA = (pdfium.FPDF_TEXTRENDERMODE_INVISIBLE, pdfium.FPDF_TEXTRENDERMODE_CLIP)

IMAGEM_DE_FUNDO = 0.5
"""Fração da página. A imagem que cobre tanto é a folha digitalizada, e não uma figura."""


def _camada_desenhada(pagina: pypdfium2.PdfPage) -> bool:
    """Se a camada é o próprio texto pintado. Na digitalização, ela é a leitura de outro programa.

    Serve para não confiar em quem errou de boa-fé: quem controla o arquivo pinta o que quiser.
    """
    largura, altura = pagina.get_size()
    tipos = (pdfium.FPDF_PAGEOBJ_TEXT, pdfium.FPDF_PAGEOBJ_IMAGE)
    for objeto in pagina.get_objects(filter=tipos):
        if objeto.type == pdfium.FPDF_PAGEOBJ_TEXT:
            if pdfium.FPDFTextObj_GetTextRenderMode(objeto) in _SEM_TINTA:
                return False
        elif objeto.level:  # as medidas são as do formulário, e não as da página
            return False
        else:
            esquerda, base, direita, topo = objeto.get_bounds()
            if (direita - esquerda) * (topo - base) >= IMAGEM_DE_FUNDO * largura * altura:
                return False
    return True


class _Aberto(NamedTuple):
    """Um PDF que passou pelos limites, antes da leitura das páginas, que é a parte cara."""

    documento: pypdfium2.PdfDocument
    declarados: list[str]
    campos: list[str]
    inventario: dict[str, int]

    @property
    def camada(self) -> str:
        return "\n".join(self.declarados)


@contextmanager
def _falha_e_arquivo_ilegivel() -> Iterator[None]:
    try:
        yield
    except pypdfium2.PdfiumError:
        raise Rejeitado("ARQUIVO_ILEGIVEL") from None


def _pagina(declarado: str, leitura: Leitura, desenhada: bool) -> dict:
    return {
        "declarado": declarado,
        "visto": leitura.linhas,
        "camada_desenhada": desenhada,
        "pouco_legiveis": leitura.pouco_legiveis,
    }


def _abrir_pdf(caminho: str) -> _Aberto:
    descompressao.limitar_memoria()
    dados, quantas, inventario, campos = _abrir(caminho)
    if quantas > MAXIMO_DE_PAGINAS:
        raise Rejeitado("PAGINAS_EXCEDIDAS")
    with _falha_e_arquivo_ilegivel():
        documento = pypdfium2.PdfDocument(dados)
        documento.init_forms()
        if not quantas or len(documento) != quantas:
            raise Rejeitado("ARQUIVO_ILEGIVEL")
        for i in range(quantas):
            largura, altura = documento.get_page_size(i)
            if largura * altura * _ESCALA**2 > MAXIMO_DE_PONTOS:
                raise Rejeitado("PAGINA_GRANDE_DEMAIS")
        declarados = [p.get_textpage().get_text_range(errors="ignore") for p in documento]
        caracteres = sum(map(len, [*declarados, *campos]))
        if caracteres > MAXIMO_DE_CARACTERES or len(campos) > MAXIMO_DE_CAMPOS:
            raise Rejeitado("TEXTO_EXCEDIDO")
    return _Aberto(documento, declarados, campos, inventario)


def _ler(pdf: _Aberto, reconhecedor: Reconhecedor) -> list[dict]:
    with _falha_e_arquivo_ilegivel():
        return [
            _pagina(
                declarado,
                reconhecedor.ler(pagina.render(scale=_ESCALA, may_draw_forms=True).to_pil()),
                _camada_desenhada(pagina),
            )
            for pagina, declarado in zip(pdf.documento, pdf.declarados, strict=True)
        ]


def _de_pdf(caminho: str) -> dict:
    pdf = _abrir_pdf(caminho)
    return {
        "paginas": _ler(pdf, Reconhecedor()),
        "campos": pdf.campos,
        "inventario": pdf.inventario,
        "texto_do_arquivo": None,
    }


def _de_docx(caminho: str, pronto: str, original: str) -> dict:
    """O texto e o inventário vêm do XML. Do desenho só interessam as páginas.

    A página do original é a testemunha. A camada de texto é exata, e não vê o que está coberto, na
    cor do fundo ou numa fonte que mente. A leitura vê, e erra uma letra ou outra. Ela fica por
    último, porque custa segundos por página.
    """
    pdf_pronto, pdf_original = _abrir_pdf(pronto), _abrir_pdf(original)
    aberto = pacote.abrir(caminho)
    inventario = dict.fromkeys(ITENS, 0) | docx.preparar(aberto)
    em_ordem = not inventario["revisao"]
    if testemunha.mostra_a_mais(pdf_pronto.camada, pdf_original.camada, em_ordem=em_ordem):
        raise Rejeitado("PAGINA_DIVERGENTE")
    inventario["retirado"] = testemunha.trechos_a_menos(pdf_pronto.camada, pdf_original.camada)
    texto, sem_uso = docx.texto(aberto, len(pdf_pronto.declarados))
    inventario["texto_auxiliar"] += sem_uso
    if len(texto) > MAXIMO_DE_CARACTERES:
        raise Rejeitado("TEXTO_EXCEDIDO")
    reconhecedor = Reconhecedor()
    paginas = _ler(pdf_pronto, reconhecedor)
    do_original = _ler(pdf_original, reconhecedor)
    vistos = ("\n".join(linha for p in ps for linha in p["visto"]) for ps in (paginas, do_original))
    if testemunha.mostra_a_mais(*vistos, em_ordem=em_ordem):
        raise Rejeitado("PAGINA_DIVERGENTE")
    apagados, na_pronta = (sum(p["pouco_legiveis"] for p in ps) for ps in (do_original, paginas))
    # O que mal se lê no original pode ser o que a pronta mostra em preto
    paginas[0]["pouco_legiveis"] += max(0, apagados - na_pronta)
    return {
        "paginas": paginas,
        "campos": [],
        "inventario": inventario,
        "texto_do_arquivo": texto,
    }


def _em_oito_bits(imagem: Image.Image) -> Image.Image:
    """Reescala o cinza de 16 bits. A conversão do Pillow corta em 255, e a página sai branca."""
    if not imagem.mode.startswith("I"):
        return imagem
    return Image.fromarray((numpy.asarray(imagem).astype(numpy.uint32) // 257).astype(numpy.uint8))


def _metadados(imagem: Image.Image) -> int:
    textos = [v for chave, v in imagem.info.items() if isinstance(v, str) or chave == "comment"]
    return len(textos) + len(_EXIF_COM_TEXTO & set(imagem.getexif()))


def _de_imagem(caminho: str) -> dict:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(caminho, formats=("PNG", "JPEG")) as imagem:
                if imagem.width * imagem.height > MAXIMO_DE_PONTOS:
                    raise Rejeitado("PAGINA_GRANDE_DEMAIS")
                imagem.load()  # o PNG pode trazer texto depois dos pontos
                metadados = _metadados(imagem)
                pagina = _em_oito_bits(ImageOps.exif_transpose(imagem)).convert("RGBA")
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise Rejeitado("PAGINA_GRANDE_DEMAIS") from None
    except (OSError, SyntaxError, ValueError):
        raise Rejeitado("ARQUIVO_ILEGIVEL") from None
    fundo = Image.new("RGBA", pagina.size, "white")
    leitura = Reconhecedor().ler(Image.alpha_composite(fundo, pagina))
    return {
        "paginas": [_pagina("", leitura, desenhada=False)],
        "campos": [],
        "inventario": {**dict.fromkeys(ITENS, 0), "metadado": metadados},
        "texto_do_arquivo": None,
    }


def converter(tipo: str, caminho: str, *desenhos: str) -> dict:
    ler = {"pdf": _de_pdf, "imagem": _de_imagem, "docx": _de_docx}[tipo]
    return {"versoes": _versoes(), **ler(caminho, *desenhos)}
