"""Reconhecimento do texto da página. Trocar o reconhecedor é trocar esta classe."""

from __future__ import annotations

from importlib import metadata
from typing import NamedTuple

import numpy
from PIL import Image
from rapidocr import RapidOCR

from .legibilidade import luminancia, pouco_legivel
from .leitura import endireitar, linhas_em_ordem

_TINTA = 16
"""Diferença para o fundo, em 255, que conta como tinta. São 6%, perto do limite do motor."""

_MARGEM = 60
_LADO_MINIMO = 736
"""Abaixo disto o motor amplia o recorte, e a letra ampliada ganha outras que não existem."""


def _intervalo(com_tinta: numpy.ndarray) -> tuple[int, int]:
    """Do primeiro ao último ponto com tinta, com margem e sem ficar menor que o mínimo."""
    pontos = numpy.flatnonzero(com_tinta)
    inicio, fim = max(int(pontos[0]) - _MARGEM, 0), int(pontos[-1]) + 1 + _MARGEM
    fim = max(fim, inicio + _LADO_MINIMO)
    passou = max(fim - len(com_tinta), 0)
    return max(inicio - passou, 0), fim - passou


def recortar(pagina: Image.Image) -> Image.Image:
    """A parte escrita da página. Numa folha quase vazia, o motor não acha uma linha sozinha."""
    cinza = numpy.asarray(pagina.convert("L")).astype(numpy.int16)
    tinta = numpy.abs(cinza - int(numpy.median(cinza))) > _TINTA
    if not tinta.any():
        return pagina
    esquerda, direita = _intervalo(tinta.any(axis=0))
    alto, baixo = _intervalo(tinta.any(axis=1))
    return pagina.crop((esquerda, alto, direita, baixo))


class Leitura(NamedTuple):
    linhas: list[str]
    """Na ordem de leitura, uma coluna de cada vez."""

    pouco_legiveis: int
    """Trechos com letra quase da cor do fundo."""


class Reconhecedor:
    """RapidOCR com os modelos que vêm no pacote. Nada é baixado."""

    versao = f"rapidocr {metadata.version('rapidocr')}"

    def __init__(self) -> None:
        self._motor = RapidOCR(
            params={
                "Global.log_level": "critical",
                "Global.return_word_box": True,
                "Global.return_single_char_box": True,
            }
        )

    def ler(self, imagem: Image.Image) -> Leitura:
        escrita = recortar(imagem.convert("RGB"))
        resultado = self._motor(numpy.asarray(escrita)[:, :, ::-1])
        if resultado.boxes is None:
            return Leitura([], 0)
        luz = luminancia(escrita)
        return Leitura(
            linhas_em_ordem(endireitar(numpy.asarray(resultado.boxes)), list(resultado.txts)),
            sum(pouco_legivel(luz, letras) for letras in resultado.word_results),
        )
