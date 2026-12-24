"""Letra quase da cor do fundo: o reconhecedor lê, e a pessoa mal enxerga."""

from __future__ import annotations

import re
from collections.abc import Sequence

import numpy
from PIL import Image

CONTRASTE_MINIMO = 2.0
"""Razão da WCAG, de 1 a 21. Em fundo branco, é o cinza #B6B6B6. A WCAG pede 4,5 no texto comum."""

_DA_ALTURA = 0.25
"""Parte da altura da linha em que a letra visível tem tinta. Um risco ocupa menos. Sozinha, falha
na etiqueta colorida, em que a linha é bem mais alta que a letra."""

_DA_LARGURA = 0.6
"""O mesmo, em larguras médias da letra. Sozinha, falha no título de letras espaçadas."""

_FOLGA = 0.1
"""Em alturas da linha, para cada lado. O motor dá o centro da letra e uma largura média, e a haste
de um E ficaria fora do quadro."""

_LETRAS = 2
"""Uma só pode ser um símbolo que o motor leu como letra."""


_BOLINHAS = re.compile(r"(?<![^\W_])[Oo0\u3007]+(?![^\W_])")
"""O motor lê a bolinha vazia de uma nota como a letra O. Em "2000" há outro algarismo ao lado."""


def luminancia(imagem: Image.Image) -> numpy.ndarray:
    """Luminância relativa de cada ponto, como a WCAG a define."""
    cor = numpy.arange(256) / 255
    linear = numpy.where(cor <= 0.04045, cor / 12.92, ((cor + 0.055) / 1.055) ** 2.4)
    pontos = linear.astype(numpy.float32)[numpy.asarray(imagem.convert("RGB"))]
    return pontos @ numpy.array([0.2126, 0.7152, 0.0722], numpy.float32)


def _quadro(
    luz: numpy.ndarray, centro: numpy.ndarray, eixos: numpy.ndarray, lados: tuple[float, float]
) -> numpy.ndarray:
    """Os pontos em volta da letra, com a linha deitada, mesmo na página torta ou girada."""
    largura, altura = (numpy.arange(-lado / 2, lado / 2 + 1) for lado in lados)
    pontos = centro + largura[None, :, None] * eixos[0] + altura[:, None, None] * eixos[1]
    x, y = numpy.rint(pontos).astype(int).transpose(2, 0, 1)
    return luz[y.clip(0, luz.shape[0] - 1), x.clip(0, luz.shape[1] - 1)]


def _fundo(quadro: numpy.ndarray) -> float:
    """A luminância mais comum."""
    quantos, limites = numpy.histogram(quadro, bins=64, range=(0, 1))
    faixa = quantos.argmax()
    return float(numpy.median(quadro[(quadro >= limites[faixa]) & (quadro <= limites[faixa + 1])]))


def _fileiras_com_tinta(quadro: numpy.ndarray) -> int:
    """Em quantas fileiras há ponto que se vê bem contra o fundo.

    Tinta de ponta a ponta não é letra: é barra, ou a margem de uma tarja mais baixa que a linha.
    """
    fundo = _fundo(quadro)
    contraste = (numpy.maximum(quadro, fundo) + 0.05) / (numpy.minimum(quadro, fundo) + 0.05)
    tinta = contraste >= CONTRASTE_MINIMO
    return int((tinta.any(axis=1) & ~tinta.all(axis=1)).sum())


def pouco_legivel(luz: numpy.ndarray, letras: Sequence[tuple[str, float, Sequence]]) -> bool:
    """Se o trecho tem letra ou número quase da cor do fundo.

    ``letras`` é o que o motor leu, uma a uma e em ordem: o caractere, a nota e os quatro cantos.
    Só olhar onde ele leu letra deixa de fora o desenho claro, e comparar cada uma com o próprio
    fundo pega a palavra apagada ao lado de uma preta.
    """
    cantos = numpy.array([quatro for *_, quatro in letras], float)
    centros = cantos.mean(axis=1)
    # O motor põe os cantos na ordem da página, e não na da linha. O sentido sai das letras
    x, y = centros[-1] - centros[0] if len(letras) > 1 else (1.0, 0.0)
    eixos = numpy.array([(x, y), (-y, x)]) / max(numpy.hypot(x, y), 1.0)
    larguras, alturas = 2 * numpy.abs((cantos - centros[:, None]) @ eixos.T).max(axis=1).T
    minimos = numpy.minimum(_DA_ALTURA * alturas, _DA_LARGURA * numpy.median(larguras))

    texto = _BOLINHAS.sub(lambda bolinhas: " " * len(bolinhas[0]), "".join(t for t, *_ in letras))
    apagadas = [
        letra
        for letra, centro, largura, altura, minimo in zip(
            texto, centros, larguras, alturas, minimos, strict=True
        )
        if letra.isalnum()
        and _fileiras_com_tinta(
            _quadro(luz, centro, eixos, (largura + 2 * _FOLGA * altura, altura))
        )
        < minimo
    ]
    return len(apagadas) >= _LETRAS
