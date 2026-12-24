"""Letra quase da cor do fundo: o reconhecedor lê, e a pessoa mal enxerga."""

from __future__ import annotations

import numpy
from PIL import Image

CONTRASTE_MINIMO = 2.0
"""Razão da WCAG, de 1 a 21. Em fundo branco, é o cinza #B6B6B6. A WCAG pede 4,5 no texto comum."""

_TINTA = 1.12
"""Contraste que conta como tinta. O reconhecedor não lê letra com menos de uns 1,2."""

_LINHA_CHEIA = 0.9
"""Fração da largura que faz de uma fileira de pontos um sublinhado ou uma borda, e não letra."""


def luminancia(imagem: Image.Image) -> numpy.ndarray:
    """Luminância relativa de cada ponto, como a WCAG a define."""
    cor = numpy.arange(256) / 255
    linear = numpy.where(cor <= 0.04045, cor / 12.92, ((cor + 0.055) / 1.055) ** 2.4)
    pontos = linear.astype(numpy.float32)[numpy.asarray(imagem.convert("RGB"))]
    return pontos @ numpy.array([0.2126, 0.7152, 0.0722], numpy.float32)


def _recorte(luz: numpy.ndarray, cantos: numpy.ndarray) -> numpy.ndarray:
    """A linha de texto no prumo, com o lado maior deitado, mesmo na página torta ou girada."""
    origem, lados = cantos[0], (cantos[1] - cantos[0], cantos[3] - cantos[0])
    curto, longo = sorted(lados, key=lambda lado: numpy.hypot(*lado))
    passos = [numpy.linspace(0, 1, max(int(numpy.hypot(*lado)), 2)) for lado in (curto, longo)]
    pontos = origem + passos[0][:, None, None] * curto + passos[1][None, :, None] * longo
    x, y = numpy.rint(pontos).astype(int).transpose(2, 0, 1)
    return luz[y.clip(0, luz.shape[0] - 1), x.clip(0, luz.shape[1] - 1)]


def _fundo(linha: numpy.ndarray) -> float:
    """A luminância mais comum."""
    quantos, limites = numpy.histogram(linha, bins=64, range=(0, 1))
    faixa = quantos.argmax()
    return float(numpy.median(linha[(linha >= limites[faixa]) & (linha <= limites[faixa + 1])]))


def pouco_legivel(luz: numpy.ndarray, cantos: numpy.ndarray) -> bool:
    """Se há na linha um trecho, da largura de uma letra ou mais, quase da cor do fundo.

    ``cantos`` traz os quatro pontos da caixa, a começar pelo de cima à esquerda, em sentido
    horário. Olhar o trecho, e não a linha inteira, pega a palavra apagada ao lado de uma preta.
    """
    linha = _recorte(luz, cantos)
    fundo = _fundo(linha)
    contraste = (numpy.maximum(linha, fundo) + 0.05) / (numpy.minimum(linha, fundo) + 0.05)
    contraste = contraste[(contraste >= CONTRASTE_MINIMO).mean(axis=1) < _LINHA_CHEIA]
    altura = linha.shape[0]
    if len(contraste) < 3:
        return False
    # O terceiro ponto mais forte da coluna, para um cisco não passar por letra
    colunas = numpy.partition(contraste, -3, axis=0)[-3]
    # Perto da letra preta sempre há ponto fraco, que é a borda dela
    vizinhas = numpy.lib.stride_tricks.sliding_window_view(
        numpy.pad(colunas, altura // 2, mode="edge"), 2 * (altura // 2) + 1
    )
    apagadas = (colunas >= _TINTA) & (vizinhas.max(axis=1) < CONTRASTE_MINIMO)
    return int(apagadas.sum()) >= altura
