"""Reconhecimento do texto da página. Trocar o reconhecedor é trocar esta classe."""

from __future__ import annotations

import hashlib
from importlib import metadata
from typing import NamedTuple

import numpy
from PIL import Image
from rapidocr import RapidOCR
from rapidocr.ch_ppocr_cls import TextClsOutput

from .legibilidade import luminancia, pouco_legivel
from .leitura import endireitar, linhas_em_ordem

_TINTA = 16
"""Diferença para o fundo, em 255, que conta como tinta. São 6%, perto do limite do motor."""

_MARGEM = 60
_LADO_MINIMO = 736
"""Abaixo disto o motor amplia o recorte, e a letra ampliada ganha outras que não existem."""

_LONGO = 2
"""Largura do trecho, em alturas dele. Abaixo disto são uma a três letras."""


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


class _Motor(RapidOCR):
    """O RapidOCR julga cada trecho sozinho e, com duas letras, vira de ponta-cabeça o que está no
    prumo: "os" sai como "SO". Aqui o trecho curto segue o lado em que está a maioria dos longos."""

    def cls_and_rotate(self, img: list[numpy.ndarray]) -> tuple[list[numpy.ndarray], TextClsOutput]:
        no_prumo, julgados = super().cls_and_rotate(img)
        longos = [trecho.shape[1] >= _LONGO * trecho.shape[0] for trecho in img]
        limiar = self.text_cls.cls_thresh
        votos = [
            lado == "180" and nota > limiar
            for (lado, nota), longo in zip(julgados.cls_res, longos, strict=True)
            if longo
        ]
        if votos:
            meia_volta = 2 * sum(votos) > len(votos)
            for i, longo in enumerate(longos):
                if not longo:
                    no_prumo[i] = numpy.rot90(img[i], 2).copy() if meia_volta else img[i]
                    # A posição de cada letra é calculada com este lado
                    julgados.cls_res[i] = ("180" if meia_volta else "0", 1.0)
        return no_prumo, julgados


class Leitura(NamedTuple):
    linhas: list[str]
    """Na ordem de leitura, uma coluna de cada vez."""

    pouco_legiveis: int
    """Trechos com letra quase da cor do fundo."""


class Reconhecedor:
    """RapidOCR com os modelos que vêm no pacote. Nada é baixado."""

    versao = f"rapidocr {metadata.version('rapidocr')}"

    def __init__(self) -> None:
        self._motor = _Motor(
            params={
                "Global.log_level": "critical",
                "Global.return_word_box": True,
                "Global.return_single_char_box": True,
            }
        )
        self._lidas: dict[tuple, Leitura] = {}

    def ler(self, imagem: Image.Image) -> Leitura:
        """A página igual a uma que este reconhecedor já leu não é lida de novo."""
        chave = imagem.size, imagem.mode, hashlib.sha256(imagem.tobytes()).digest()
        if chave not in self._lidas:
            self._lidas[chave] = self._ler(imagem)
        return self._lidas[chave]

    def _ler(self, imagem: Image.Image) -> Leitura:
        escrita = recortar(imagem.convert("RGB"))
        resultado = self._motor(numpy.asarray(escrita)[:, :, ::-1])
        if resultado.boxes is None:
            return Leitura([], 0)
        luz = luminancia(escrita)
        return Leitura(
            linhas_em_ordem(endireitar(numpy.asarray(resultado.boxes)), list(resultado.txts)),
            sum(pouco_legivel(luz, letras) for letras in resultado.word_results),
        )
