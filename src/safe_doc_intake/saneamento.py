"""Estágio 2: normalização do texto e contagem do que a pessoa não vê."""

from __future__ import annotations

import unicodedata

_FAIXAS_INVISIVEIS = (
    (0x00AD, 0x00AD),  # hífen opcional
    (0x180E, 0x180E),  # separador de vogal mongol
    (0x200B, 0x200F),  # largura zero e marcas de direção
    (0x202A, 0x202E),  # controles de direção
    (0x2060, 0x2064),  # juntor de palavra e operadores invisíveis
    (0x2066, 0x2069),  # isolamentos de direção
    (0xFEFF, 0xFEFF),  # marca de ordem de bytes no meio do texto
    (0xE0000, 0xE007F),  # bloco de etiquetas
)

_CONTROLES_PERMITIDOS = {"\n", "\t"}


def _invisivel(caractere: str) -> bool:
    ponto = ord(caractere)
    if any(inicio <= ponto <= fim for inicio, fim in _FAIXAS_INVISIVEIS):
        return True
    return unicodedata.category(caractere) == "Cc" and caractere not in _CONTROLES_PERMITIDOS


def sanear(texto: str) -> tuple[str, int]:
    """Devolve o texto sem caractere invisível, em forma canônica, e quantos saíram."""
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    visiveis = [c for c in texto if not _invisivel(c)]
    removidos = len(texto) - len(visiveis)
    return unicodedata.normalize("NFKC", "".join(visiveis)), removidos


def texto_oculto(declarado: str, visivel: str) -> int:
    """Linhas que a máquina extrai e a pessoa não vê. Zero quando as duas visões coincidem."""
    vistas = {linha.strip() for linha in visivel.splitlines() if linha.strip()}
    return sum(
        1 for linha in declarado.splitlines() if linha.strip() and linha.strip() not in vistas
    )
