"""Reconhecimento do texto da página. Trocar o reconhecedor é trocar esta classe."""

from __future__ import annotations

from importlib import metadata

import numpy
from PIL import Image
from rapidocr import RapidOCR

AFASTAMENTO = 1.5
"""Vão máximo entre duas caixas da mesma linha, em alturas de texto. Mais que isso é coluna."""


def juntar_linhas(caixas: list[tuple[float, float, float, float]], textos: list[str]) -> list[str]:
    """Une caixas vizinhas na mesma altura. O detector às vezes parte uma linha em duas.

    Cada caixa é (esquerda, topo, direita, base), na ordem do detector: de cima para baixo.
    """
    linhas: list[tuple[list[float], str]] = []
    for caixa, texto in sorted(zip(caixas, textos, strict=True), key=lambda par: par[0][0]):
        esquerda, topo, direita, base = caixa
        altura = base - topo
        for anterior, i in ((linha, i) for i, (linha, _) in enumerate(linhas)):
            comum = min(base, anterior[3]) - max(topo, anterior[1])
            mesma_altura = comum > 0.5 * min(altura, anterior[3] - anterior[1])
            if mesma_altura and -altura < esquerda - anterior[2] < AFASTAMENTO * altura:
                unida = [anterior[0], min(topo, anterior[1]), direita, max(base, anterior[3])]
                linhas[i] = (unida, f"{linhas[i][1]} {texto}")
                break
        else:
            linhas.append((list(caixa), texto))
    return [texto for _, texto in sorted(linhas, key=lambda linha: (linha[0][1], linha[0][0]))]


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
