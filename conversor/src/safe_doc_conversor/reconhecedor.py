"""Reconhecimento do texto da página. Trocar o reconhecedor é trocar esta classe."""

from __future__ import annotations

import hashlib
from importlib import metadata
from itertools import islice
from math import ceil
from statistics import fmean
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

_JANELA = 4
"""Largura, em alturas do trecho, do pedaço em que o motor julga de que lado ele está."""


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


def _janelas(trecho: numpy.ndarray) -> list[numpy.ndarray]:
    """O trecho inteiro, em pedaços do tamanho que o motor julga."""
    altura, largura = trecho.shape[:2]
    janela = _JANELA * altura
    comecos = numpy.linspace(0, max(largura - janela, 0), ceil(largura / janela), dtype=int)
    return [trecho[:, comeco : comeco + janela] for comeco in comecos]


class _Motor(RapidOCR):
    """O RapidOCR julga de que lado está cada trecho só pelo meio dele, e vira o que está no prumo:
    a linha com "99,9%" no meio sai como lixo, e "os", como "SO". Aqui vale a média da linha toda.
    O trecho curto ou duvidoso só vira se a maioria dos longos está virada com certeza: numa folha
    fora de foco, o motor pende para esse lado sem certeza nenhuma."""

    def cls_and_rotate(self, img: list[numpy.ndarray]) -> tuple[list[numpy.ndarray], TextClsOutput]:
        janelas = [_janelas(trecho) for trecho in img]
        _, julgados = super().cls_and_rotate([j for do_trecho in janelas for j in do_trecho])
        de_cabeca = (nota if lado == "180" else 1 - nota for lado, nota in julgados.cls_res)
        notas = [fmean(islice(de_cabeca, len(do_trecho))) for do_trecho in janelas]
        longos = [trecho.shape[1] >= _LONGO * trecho.shape[0] for trecho in img]
        certeza = self.text_cls.cls_thresh
        de_ponta_cabeca = sum(
            longo and nota > certeza for nota, longo in zip(notas, longos, strict=True)
        )
        da_pagina = 2 * de_ponta_cabeca > sum(longos)
        virados = [
            nota > certeza if longo and max(nota, 1 - nota) > certeza else da_pagina
            for nota, longo in zip(notas, longos, strict=True)
        ]
        no_prumo = [
            numpy.rot90(trecho, 2).copy() if virado else trecho
            for trecho, virado in zip(img, virados, strict=True)
        ]
        # A posição de cada letra é calculada com este lado
        lados = [("180" if virado else "0", 1.0) for virado in virados]
        return no_prumo, TextClsOutput(img_list=no_prumo, cls_res=lados, elapse=julgados.elapse)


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
