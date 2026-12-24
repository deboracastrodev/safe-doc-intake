"""A página pronta contra a página do arquivo como ele veio.

A pipe muda o documento antes de o desenhar, e tirar um pedaço pode mostrar o que ele escondia. A
página do arquivo como veio é a testemunha: o que só aparece na pronta foi a pipe que mostrou.

As duas saem do mesmo programa. Por isso a conta é mais rígida que a das duas visões, e basta uma
palavra. Só as letras entram: o número da página muda quando a versão final tem outro tamanho.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterator

_LETRAS = re.compile(r"[^\W\d_]+")

TRIGRAMAS_NOVOS = 5
"""Seguidos. Uma palavra nova de três letras traz cinco. Emendar as pontas de um corte, só dois."""


def _linhas(texto: str) -> list[tuple[str, ...]]:
    """As palavras de cada linha."""
    limpo = unicodedata.normalize("NFKC", texto).casefold()
    return [tuple(_LETRAS.findall(linha)) for linha in limpo.splitlines()]


def _sem_repetir(linhas: list[tuple[str, ...]], conhecidas: list[tuple[str, ...]]) -> list[str]:
    """As palavras, sem a linha que só repete outra vez uma conhecida.

    A versão final quebra a página noutro lugar, e um cabeçalho ou o título de uma tabela pode
    aparecer uma vez a mais. O que o original já mostra não é novo.
    """
    restam = Counter(conhecidas)
    palavras: list[str] = []
    for linha in linhas:
        if linha not in restam:
            palavras += linha
        elif restam[linha] > 0:
            restam[linha] -= 1
            palavras += linha
    return palavras


def _sobras(palavras: list[str], do_outro_lado: list[str]) -> list[str]:
    """As palavras sem par, emendadas as que se seguem: a linha pode quebrar no meio de uma."""
    pares = Counter(do_outro_lado)
    sobras: list[str] = []
    emendar = False
    for palavra in palavras:
        if pares[palavra] > 0:
            pares[palavra] -= 1
            emendar = False
        elif emendar:
            sobras[-1] += palavra
        else:
            sobras.append(palavra)
            emendar = True
    return sobras


def _trigramas(palavras: list[str]) -> Iterator[str]:
    for palavra in palavras:
        com_pontas = f"  {palavra}  "
        yield from (com_pontas[i : i + 3] for i in range(len(palavra) + 2))


def mostra_a_mais(pronta: str, original: str) -> bool:
    """Se a página pronta tem um trecho que a original não mostra. Cada palavra dela vale uma vez.

    As palavras iguais saem primeiro, dos dois lados. Sem isso, num texto longo, as sílabas das
    outras palavras cobririam o trecho novo. As que sobram vêm de um corte no meio delas, ou são
    esse trecho, e então quase nada delas está no que sobrou da original.
    """
    do_original = _linhas(original)
    da_pronta = _sem_repetir(_linhas(pronta), do_original)
    palavras = [palavra for linha in do_original for palavra in linha]
    disponiveis = Counter(_trigramas(_sobras(palavras, da_pronta)))
    seguidos = 0
    for trigrama in _trigramas(_sobras(da_pronta, palavras)):
        falta = disponiveis[trigrama] <= 0
        disponiveis[trigrama] -= 1
        seguidos = seguidos + 1 if falta else 0
        if seguidos == TRIGRAMAS_NOVOS:
            return True
    return False
