"""A página pronta contra a página do arquivo como ele veio.

A pipe muda o documento antes de o desenhar, e tirar um pedaço pode mostrar o que ele escondia. A
página do arquivo como veio é a testemunha: o que só aparece na pronta foi a pipe que mostrou.

As duas saem do mesmo programa, na camada de texto, sem erro de reconhecimento. Por isso a conta é
mais rígida que a das duas visões, e basta uma palavra. Só as letras entram: o número da página muda
quando a versão final tem outro tamanho.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

_LETRAS = re.compile(r"[^\W\d_]+")

TRIGRAMAS_NOVOS = 5
"""Seguidos. Três letras a mais no meio de um texto criam cinco, e tirar um trecho cria só dois."""


def _trigramas(texto: str) -> list[str]:
    letras = "".join(_LETRAS.findall(unicodedata.normalize("NFKC", texto).casefold()))
    letras = f"  {letras}  "  # as pontas também contam: sem isto, uma palavra sozinha teria menos
    return [letras[i : i + 3] for i in range(len(letras) - 2)]


def mostra_a_mais(pronta: str, original: str) -> bool:
    """Se a página pronta tem um trecho que a original não mostra. Cada letra dela vale uma vez."""
    disponiveis = Counter(_trigramas(original))
    seguidos = 0
    for trigrama in _trigramas(pronta):
        falta = disponiveis[trigrama] <= 0
        disponiveis[trigrama] -= 1
        seguidos = seguidos + 1 if falta else 0
        if seguidos == TRIGRAMAS_NOVOS:
            return True
    return False
