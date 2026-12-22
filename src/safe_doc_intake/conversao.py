"""Estágio 1: conversão.

No esqueleto, só texto puro é convertido, e a conversão é uma decodificação. PDF, DOCX e
imagem entram na fase "pipe completa", com o conversor num contêiner sem rede. A interface
já é a definitiva: duas visões do documento e um inventário.
"""

from __future__ import annotations

from dataclasses import dataclass, field


class TipoAindaNaoSuportado(Exception):
    """O tipo é aceito pelo projeto, mas o conversor dele ainda não existe."""


@dataclass(frozen=True)
class Convertido:
    texto_declarado: str
    """O que a máquina extrai da camada de texto."""

    texto_visivel: str
    """O que uma pessoa vê na página renderizada."""

    paginas: int | None = None
    itens_ativos: tuple[str, ...] = field(default_factory=tuple)
    """Scripts, anexos e ações que o arquivo carrega, só pelo nome do tipo."""


def converter(tipo: str, dados: bytes) -> Convertido:
    if tipo != "texto":
        raise TipoAindaNaoSuportado(tipo)
    texto = dados.decode("utf-8")
    return Convertido(texto_declarado=texto, texto_visivel=texto)
