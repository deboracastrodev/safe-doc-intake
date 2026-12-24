"""A página pronta contra a página do arquivo como ele veio.

A pipe muda o documento antes de o desenhar, e tirar um pedaço pode mostrar o que ele escondia. A
página do arquivo como veio é a testemunha: o que só está na pronta foi a pipe que mostrou, e o que
falta nela foi a pipe que tirou.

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


def _palavras(texto: str) -> list[str]:
    return [palavra for linha in _linhas(texto) for palavra in linha]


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


def _escritos(camada: str) -> set[str]:
    """Os trechos de cada palavra, e os da camada emendada: a letra pode vir uma a uma."""
    palavras = _palavras(camada)
    return {trecho for texto in (*palavras, "".join(palavras)) for trecho in _trechos(texto)}


def _tem_figura_com_texto(lida: str, camada: str) -> bool:
    """Se a leitura traz pelo menos uma palavra que a camada não tem.

    Quem lê errado troca umas letras por outras. O que está numa figura vem a mais.
    """
    lidas, escritas = _palavras(lida), _palavras(camada)
    a_mais, por_ler = (
        sum(map(len, _sobras(*lados))) for lados in ((lidas, escritas), (escritas, lidas))
    )
    return a_mais - por_ler >= _TRECHO


def mostra_a_mais(pronta: str, original: str, camada: str | None = None) -> bool:
    """Se a página pronta tem uma palavra que a original não mostra. Cada uma dela vale uma vez.

    A sobra da pronta vem de um corte no meio de uma palavra, ou é a palavra nova, e então quase
    nada dela está no que sobrou da original.

    A leitura vem com a camada de texto da pronta, e só vale o trecho que está nas duas, a não ser
    que haja figura com texto. O reconhecedor inventa palavra, e inventa outra quando a linha muda
    de lugar.
    """
    conhecidas = _palavras(original)
    da_pronta = _sem_repetir(_linhas(pronta), _linhas(original))
    do_original = _sobras(conhecidas, da_pronta)
    disponiveis = Counter(trecho for sobra in do_original for trecho in _trechos(sobra))
    qualquer = camada is None or _tem_figura_com_texto(pronta, camada)
    escritos = None if qualquer else _escritos(camada)
    for sobra in _sobras(da_pronta, conhecidas):
        seguidos = 0
        for trecho in _trechos(sobra):
            falta = disponiveis[trecho] <= 0 and (escritos is None or trecho in escritos)
            disponiveis[trecho] -= 1
            seguidos = seguidos + 1 if falta else 0
            if seguidos == NOVOS_SEGUIDOS:
                return True
    return False


def trechos_a_menos(pronta: str, original: str) -> int:
    """Quantas palavras da original, ou grupos seguidos delas, faltam na pronta.

    Basta uma, de qualquer tamanho: um "não" a menos inverte a frase, e isto só vira ressalva.
    """
    do_original, da_pronta = _palavras(original), _palavras(pronta)
    faltam = Counter(_sobras(do_original, da_pronta)) - Counter(_sobras(da_pronta, do_original))
    return faltam.total()
