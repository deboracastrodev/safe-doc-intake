"""Quanto o arquivo ocupa descompactado. É a primeira conferência, antes de qualquer outro uso.

O limite é absoluto, e não uma proporção: uma página digitalizada em branco comprime mil vezes e é
legítima.
"""

from __future__ import annotations

import math

import pikepdf
from pikepdf import settings

from . import Rejeitado

MAXIMO_DESCOMPACTADO = 300 * 1024 * 1024
"""No documento inteiro. Dez páginas A4 digitalizadas a 300 dpi em cores ocupam 261 milhões."""

_DE_IMAGEM = {"/DCTDecode", "/DCT", "/JPXDecode", "/CCITTFaxDecode", "/CCF", "/JBIG2Decode"}
"""O qpdf não abre estes. O tamanho sai das medidas que a imagem declara."""

_DE_UM_BIT = {"/CCITTFaxDecode", "/CCF", "/JBIG2Decode"}
_COMPONENTES = {"/DeviceGray": 1, "/G": 1, "/CalGray": 1, "/Indexed": 1, "/I": 1, "/DeviceCMYK": 4}


def limitar_memoria() -> None:
    """Os limites de descompressão do qpdf vêm desligados. Valem para o processo inteiro."""
    settings.set_qpdf_limits(
        doc_max_warnings=1000,
        max_stream_filters=5,
        dct_max_memory=MAXIMO_DESCOMPACTADO,
        flate_max_memory=MAXIMO_DESCOMPACTADO,
        png_max_memory=MAXIMO_DESCOMPACTADO,
        run_length_max_memory=MAXIMO_DESCOMPACTADO,
        tiff_max_memory=MAXIMO_DESCOMPACTADO,
    )


def passou_da_memoria(aviso: object) -> bool:
    """O qpdf não tem um erro próprio para isto. Só o texto diz."""
    return "memory limit exceeded" in str(aviso)


def _lista(valor: object) -> list:
    if valor is None:
        return []
    return list(valor) if isinstance(valor, pikepdf.Array) else [valor]


def _inteiro(valor: object) -> int:
    return max(0, valor) if isinstance(valor, int) else 0


def _declarado(fluxo: pikepdf.Stream, filtros: list[str]) -> int:
    """Bytes da imagem aberta, pelas medidas que ela declara. Zero quando não é imagem."""
    pontos = _inteiro(fluxo.get("/Width")) * _inteiro(fluxo.get("/Height"))
    if fluxo.get("/ImageMask") is True or _DE_UM_BIT & set(filtros):
        return math.ceil(pontos / 8)
    espaco = _lista(fluxo.get("/ColorSpace"))
    nome = str(espaco[0]) if espaco else ""
    componentes = _COMPONENTES.get(nome, 3)
    if nome == "/ICCBased" and len(espaco) > 1 and isinstance(espaco[1], pikepdf.Stream):
        componentes = _inteiro(espaco[1].get("/N")) or 3
    return math.ceil(pontos * componentes * (_inteiro(fluxo.get("/BitsPerComponent")) or 8) / 8)


def _aberto(fluxo: pikepdf.Stream, filtros: list[str]) -> int:
    """Bytes depois dos filtros que o qpdf abre. Uma imagem JPEG pode vir dentro de um Flate."""
    antes = next((i for i, f in enumerate(filtros) if f in _DE_IMAGEM), len(filtros))
    try:
        if antes == len(filtros):
            return len(fluxo.read_bytes(pikepdf.StreamDecodeLevel.specialized))
        if not antes:
            return 0
        with pikepdf.new() as avulso:
            parte = avulso.make_stream(fluxo.read_raw_bytes())
            parte.Filter = pikepdf.Array([pikepdf.Name(f) for f in filtros[:antes]])
            return len(parte.read_bytes(pikepdf.StreamDecodeLevel.specialized))
    except (pikepdf.PdfError, RuntimeError) as erro:
        if passou_da_memoria(erro):
            raise Rejeitado("DESCOMPRESSAO_EXCEDIDA") from None
        return 0  # fluxo quebrado ou filtro que o qpdf não conhece


def conferir(pdf: pikepdf.Pdf) -> None:
    """Rejeita o arquivo que passa do limite. Para no primeiro fluxo que o faz passar."""
    total = 0
    for objeto in pdf.objects:
        if not isinstance(objeto, pikepdf.Stream):
            continue
        filtros = [str(filtro) for filtro in _lista(objeto.get("/Filter"))]
        tamanho = _declarado(objeto, filtros)
        # As medidas primeiro: se elas já passam do limite, nem precisa abrir
        if total + tamanho <= MAXIMO_DESCOMPACTADO:
            tamanho = max(tamanho, _aberto(objeto, filtros))
        total += tamanho
        if total > MAXIMO_DESCOMPACTADO:
            raise Rejeitado("DESCOMPRESSAO_EXCEDIDA")
    # Tabela e objetos comprimidos o qpdf abre sozinho, e o excesso neles só vira aviso
    if any(map(passou_da_memoria, pdf.get_warnings())):
        raise Rejeitado("DESCOMPRESSAO_EXCEDIDA")
