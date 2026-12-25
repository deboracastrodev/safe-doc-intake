"""Por onde o pedido chega a cada modelo, e com que chave.

É o único lugar em que a medição escolhe o cliente: o que se congela sai do mesmo que faz a chamada.
"""

from __future__ import annotations

import os
from collections.abc import Iterable

from safe_doc_intake.anthropic import ClienteAnthropic
from safe_doc_intake.openrouter import ClienteOpenRouter
from safe_doc_intake.provedor import ClienteDeProvedor

VARIAVEIS = {"openrouter": "OPENROUTER_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}
"""De onde vem a chave de cada caminho."""


def construir_cliente(modelo: dict, chave: str) -> ClienteDeProvedor:
    """``modelo`` é um dos congelados."""
    match modelo["caminho"]:
        case "openrouter":
            return ClienteOpenRouter(modelo["modelo"], modelo["provedor"], chave)
        case "anthropic":
            if modelo["provedor"] or modelo["responde"][1]:
                raise ValueError("o caminho direto não tem provedor, e o congelamento diria um")
            return ClienteAnthropic(modelo["modelo"], modelo["preco"], chave)
        case outro:
            raise ValueError(f"não há caminho {outro}")


def ler_chaves(modelos: Iterable[dict]) -> dict[str, str]:
    """Uma por caminho usado. A que falta para tudo antes do primeiro gasto."""
    usados = sorted({modelo["caminho"] for modelo in modelos})
    chaves = {caminho: os.environ.get(VARIAVEIS[caminho], "") for caminho in usados}
    if faltam := [VARIAVEIS[caminho] for caminho, chave in chaves.items() if not chave]:
        raise SystemExit(f"falta a chave: {', '.join(faltam)}")
    return chaves
