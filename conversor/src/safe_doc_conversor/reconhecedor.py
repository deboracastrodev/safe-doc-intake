"""Reconhecimento do texto da página. Trocar o reconhecedor é trocar esta classe."""

from __future__ import annotations

from importlib import metadata

import numpy
from PIL import Image
from rapidocr import RapidOCR

AFASTAMENTO = 1.5
"""Vão máximo entre duas caixas da mesma linha, em alturas de texto. Mais que isso é coluna."""

Caixa = tuple[float, float, float, float]
"""Esquerda, topo, direita e base."""


def _vertical(caixa: Caixa, texto: str) -> bool:
    """Texto girado. A altura dele não é a altura da letra, e não serve para medir vão."""
    esquerda, topo, direita, base = caixa
    return len(texto) > 2 and base - topo > 1.5 * (direita - esquerda)


def _mesma_altura(a: Caixa, b: Caixa) -> bool:
    comum = min(a[3], b[3]) - max(a[1], b[1])
    return comum > 0.5 * min(a[3] - a[1], b[3] - b[1])


def juntar_linhas(caixas: list[Caixa], textos: list[str]) -> list[str]:
    """As linhas de cima para baixo e, na mesma altura, da esquerda para a direita.

    O detector às vezes parte uma linha em duas caixas vizinhas, que aqui voltam a ser uma.
    Texto girado sai como linha própria.
    """
    fileiras: list[list[tuple[Caixa, str]]] = []
    girados = []
    for caixa, texto in sorted(zip(caixas, textos, strict=True), key=lambda par: par[0][1]):
        if _vertical(caixa, texto):
            girados.append(texto)
        elif fileiras and _mesma_altura(fileiras[-1][0][0], caixa):
            fileiras[-1].append((caixa, texto))
        else:
            fileiras.append([(caixa, texto)])

    linhas = []
    for fileira in fileiras:
        anterior = None
        for caixa, texto in sorted(fileira, key=lambda par: par[0][0]):
            altura = caixa[3] - caixa[1]
            if anterior and caixa[0] - anterior[2] < AFASTAMENTO * altura:
                linhas[-1] += f" {texto}"
            else:
                linhas.append(texto)
            anterior = caixa
    return linhas + girados


class Reconhecedor:
    """RapidOCR com os modelos que vêm no pacote. Nada é baixado."""

    versao = f"rapidocr {metadata.version('rapidocr')}"

    def __init__(self) -> None:
        self._motor = RapidOCR(params={"Global.log_level": "critical"})

    def linhas(self, imagem: Image.Image) -> list[str]:
        """As linhas da página, de cima para baixo. Colunas saem intercaladas (decisão 0001)."""
        resultado = self._motor(numpy.asarray(imagem.convert("RGB"))[:, :, ::-1])
        if resultado.boxes is None:
            return []
        caixas = [
            (*map(float, caixa.min(axis=0)), *map(float, caixa.max(axis=0)))
            for caixa in resultado.boxes
        ]
        return juntar_linhas(caixas, list(resultado.txts))
