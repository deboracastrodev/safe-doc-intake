"""As duas visões de cada página: o texto que o arquivo declara e o que a pessoa vê."""

from __future__ import annotations

import warnings
from importlib import metadata

import pypdfium2
from PIL import Image, ImageOps

from . import Rejeitado
from .inventario import ITENS, inventariar, limitar_memoria, valores_de_campos
from .reconhecedor import Reconhecedor

RESOLUCAO = 300
MAXIMO_DE_PAGINAS = 10
MAXIMO_DE_PONTOS = 20_000_000
"""Por página. A3 a 300 dpi tem 17,4 milhões."""


def _versoes() -> dict[str, str]:
    return {
        "conversor": metadata.version("safe-doc-conversor"),
        "pdfium": f"pypdfium2 {metadata.version('pypdfium2')}",
        "reconhecedor": Reconhecedor.versao,
    }


def _de_pdf(caminho: str) -> tuple[list[dict], dict[str, int]]:
    limitar_memoria()
    inventario = inventariar(caminho)
    try:
        documento = pypdfium2.PdfDocument(caminho)
        documento.init_forms()
        if not 0 < len(documento) <= MAXIMO_DE_PAGINAS:
            raise Rejeitado("PAGINAS_EXCEDIDAS" if len(documento) else "ARQUIVO_ILEGIVEL")
        medidas = [documento.get_page_size(i) for i in range(len(documento))]
        escala = RESOLUCAO / 72
        if any(largura * altura * escala**2 > MAXIMO_DE_PONTOS for largura, altura in medidas):
            raise Rejeitado("PAGINA_GRANDE_DEMAIS")
        reconhecedor = Reconhecedor()
        paginas = []
        for pagina in documento:
            declarado = pagina.get_textpage().get_text_range(errors="ignore")
            imagem = pagina.render(scale=escala, may_draw_forms=True).to_pil()
            paginas.append({"declarado": declarado, "visto": reconhecedor.linhas(imagem)})
    except pypdfium2.PdfiumError:
        raise Rejeitado("ARQUIVO_ILEGIVEL") from None
    # O campo de formulário não está na camada de texto. O valor entra na primeira página: a
    # comparação é por documento, e a posição não importa.
    if campos := valores_de_campos(caminho):
        paginas[0]["declarado"] = "\n".join([paginas[0]["declarado"], *campos])
    return paginas, inventario


def _de_imagem(caminho: str) -> tuple[list[dict], dict[str, int]]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(caminho, formats=("PNG", "JPEG")) as imagem:
                if imagem.width * imagem.height > MAXIMO_DE_PONTOS:
                    raise Rejeitado("PAGINA_GRANDE_DEMAIS")
                pagina = ImageOps.exif_transpose(imagem).convert("RGBA")
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise Rejeitado("PAGINA_GRANDE_DEMAIS") from None
    except (OSError, SyntaxError, ValueError):
        raise Rejeitado("ARQUIVO_ILEGIVEL") from None
    fundo = Image.new("RGBA", pagina.size, "white")
    visto = Reconhecedor().linhas(Image.alpha_composite(fundo, pagina))
    return [{"declarado": "", "visto": visto}], dict.fromkeys(ITENS, 0)


def converter(tipo: str, caminho: str) -> dict:
    paginas, inventario = {"pdf": _de_pdf, "imagem": _de_imagem}[tipo](caminho)
    return {"versoes": _versoes(), "paginas": paginas, "inventario": inventario}
