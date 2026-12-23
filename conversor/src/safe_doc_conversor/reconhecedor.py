"""Reconhecimento do texto da página. Trocar o reconhecedor é trocar esta classe."""

from __future__ import annotations

from importlib import metadata

import numpy
from PIL import Image
from rapidocr import RapidOCR

from .leitura import endireitar, linhas_em_ordem


class Reconhecedor:
    """RapidOCR com os modelos que vêm no pacote. Nada é baixado."""

    versao = f"rapidocr {metadata.version('rapidocr')}"

    def __init__(self) -> None:
        self._motor = RapidOCR(params={"Global.log_level": "critical"})

    def linhas(self, imagem: Image.Image) -> list[str]:
        """As linhas da página na ordem de leitura, uma coluna de cada vez."""
        resultado = self._motor(numpy.asarray(imagem.convert("RGB"))[:, :, ::-1])
        if resultado.boxes is None:
            return []
        return linhas_em_ordem(endireitar(numpy.asarray(resultado.boxes)), list(resultado.txts))
