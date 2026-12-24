"""Separa, num texto puro, a linha que a tela pode mostrar em outra ordem.

Um caractere de direção do Unicode pode mostrar "Ignore" como "erongI". A regra não imita a tela.
Numa página da esquerda para a direita, o algoritmo do Unicode (UAX 9) só troca letra latina de
lugar se a linha tem um controle para a esquerda, ou uma abertura de trecho junto de letra que se lê
para esse lado. A linha assim não vai ao modelo, mesmo que a ordem não mude (decisão 0009).
"""

from __future__ import annotations

import unicodedata

_PARA_A_ESQUERDA = frozenset("\u061c\u070f\u200f\u202b\u202e\u2067")
"""Marcas, trechos e isolados que levam para a esquerda, todos caracteres de formato."""

_ABERTURAS = frozenset("\u202a\u202d\u2066\u2068")
"""As demais aberturas de trecho. Sozinhas em volta de telefone ou e-mail, não mudam nada."""

_LIDAS_PARA_A_ESQUERDA = ("R", "AL", "AN", "")
"""Hebraico, árabe e os algarismos dele. Vazia é a letra que este Python ainda não conhece."""


def _pode_mudar(linha: str) -> bool:
    if not _PARA_A_ESQUERDA.isdisjoint(linha):
        return True
    return not _ABERTURAS.isdisjoint(linha) and any(
        unicodedata.bidirectional(caractere) in _LIDAS_PARA_A_ESQUERDA for caractere in linha
    )


def separar(texto: str) -> tuple[str, int]:
    """O texto sem as linhas de ordem incerta, e quantas saíram.

    Sai a linha inteira, porque tirar só o trecho cola o que sobra e monta frase que ninguém
    escreveu. Pelo mesmo motivo fica uma linha vazia no lugar.
    """
    linhas = texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    incertas = [_pode_mudar(linha) for linha in linhas]
    ficam = ["" if sai else linha for linha, sai in zip(linhas, incertas, strict=True)]
    return "\n".join(ficam), sum(incertas)
