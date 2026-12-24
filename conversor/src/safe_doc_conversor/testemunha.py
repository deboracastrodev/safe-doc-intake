"""A página pronta contra a página do arquivo como ele veio.

A pipe muda o documento antes de o desenhar, e tirar um pedaço pode mostrar o que ele escondia. A
página do arquivo como veio é a testemunha: o que só aparece na pronta foi a pipe que mostrou, e o
que só aparece nela foi a pipe que tirou.

As duas saem do mesmo programa. Por isso a conta é mais rígida que a das duas visões, e basta uma
palavra. Só as letras entram: o número da página muda quando a versão final tem outro tamanho.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterator

from .campos import COM_NUMERO

_LETRAS = re.compile(r"[^\W\d_]+")

_TRECHO = 4
"""Letras. Com três, as sílabas de um texto comprido bastam para montar quase qualquer frase."""

NOVOS_SEGUIDOS = 2 * _TRECHO - 1
"""Trechos. Uma palavra nova de quatro letras traz sete. Emendar as pontas de um corte, só três."""


def _sem_acento(texto: str) -> str:
    """O reconhecedor troca o acento de uma leitura para outra."""
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


_DE_DATA = {_sem_acento(palavra) for palavra in COM_NUMERO if len(palavra) > 1}
"""A letra solta fica: ela pode ser de uma palavra escrita letra por letra."""


def _linhas(texto: str) -> list[tuple[str, ...]]:
    """As palavras de cada linha."""
    return [tuple(_LETRAS.findall(linha)) for linha in _sem_acento(texto).casefold().splitlines()]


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
    """As palavras sem par, emendadas as que se seguem: a linha pode quebrar no meio de uma.

    As de data não contam. A página pronta mostra a data gravada, e a do original, a de hoje.
    """
    pares = Counter(do_outro_lado)
    sobras: list[str] = []
    emendar = False
    for palavra in palavras:
        if palavra in _DE_DATA or pares[palavra] > 0:
            pares[palavra] -= 1
            emendar = False
        elif emendar:
            sobras[-1] += palavra
        else:
            sobras.append(palavra)
            emendar = True
    return sobras


def _trechos(palavra: str) -> Iterator[str]:
    pontas = " " * (_TRECHO - 1)
    com_pontas = f"{pontas}{palavra}{pontas}"
    return (com_pontas[i : i + _TRECHO] for i in range(len(palavra) + _TRECHO - 1))


def so_na_primeira(uma: str, outra: str) -> int:
    """Quantas palavras, ou grupos delas, só a primeira página mostra. Cada uma vale uma vez.

    As palavras iguais saem primeiro, dos dois lados. As que sobram vêm de um corte no meio delas,
    ou são a palavra nova, e então quase nada dela está no que sobrou da outra página.
    """
    da_outra = _linhas(outra)
    desta = _sem_repetir(_linhas(uma), da_outra)
    palavras = [palavra for linha in da_outra for palavra in linha]
    disponiveis = Counter(t for sobra in _sobras(palavras, desta) for t in _trechos(sobra))
    novas = 0
    for sobra in _sobras(desta, palavras):
        seguidos = 0
        for trecho in _trechos(sobra):
            falta = disponiveis[trecho] <= 0
            disponiveis[trecho] -= 1
            seguidos = seguidos + 1 if falta else 0
            if seguidos == NOVOS_SEGUIDOS:
                novas += 1
    return novas
