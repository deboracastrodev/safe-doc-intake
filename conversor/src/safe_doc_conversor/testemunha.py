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
"""Seguidos. Uma palavra nova de três letras traz cinco. Emendar as pontas de um corte, só dois."""


def _palavras(texto: str) -> list[str]:
    return _LETRAS.findall(unicodedata.normalize("NFKC", texto).casefold())


def _trigramas(palavra: str) -> list[str]:
    com_pontas = f"  {palavra}  "
    return [com_pontas[i : i + 3] for i in range(len(palavra) + 2)]


def mostra_a_mais(pronta: str, original: str) -> bool:
    """Se a página pronta tem um trecho que a original não mostra. Cada palavra dela vale uma vez.

    As palavras iguais saem primeiro, dos dois lados. Sem isso, num texto longo, as sílabas das
    outras palavras cobririam o trecho novo. As que sobram vêm de um corte no meio delas, ou são
    esse trecho, e então quase nada delas está no que sobrou da original.
    """
    sobram = Counter(_palavras(original))
    novas = []
    for palavra in _palavras(pronta):
        if sobram[palavra] > 0:
            sobram[palavra] -= 1
        else:
            novas.append(palavra)
    disponiveis = Counter(t for palavra in sobram.elements() for t in _trigramas(palavra))
    seguidos = 0
    for trigrama in (t for palavra in novas for t in _trigramas(palavra)):
        falta = disponiveis[trigrama] <= 0
        disponiveis[trigrama] -= 1
        seguidos = seguidos + 1 if falta else 0
        if seguidos == TRIGRAMAS_NOVOS:
            return True
    return False
