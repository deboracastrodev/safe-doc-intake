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
from difflib import SequenceMatcher

from .campos import DE_DATA

_LETRAS = re.compile(r"[^\W\d_]+")

_TRECHO = 4
"""Letras. Com três, as sílabas de um texto comprido bastam para montar quase qualquer frase."""

NOVOS_SEGUIDOS = 2 * _TRECHO - 1
"""Trechos. Uma palavra nova de quatro letras traz sete. Emendar as pontas de um corte, só três."""


def _sem_acento(texto: str) -> str:
    """O reconhecedor troca o acento de uma leitura para outra."""
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


_DE_DATA = {_sem_acento(palavra) for palavra in DE_DATA if len(palavra) > 1}
"""A letra solta fica: ela pode ser de uma palavra escrita letra por letra."""


def _palavras(texto: str) -> list[str]:
    return _LETRAS.findall(_sem_acento(texto).casefold())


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


def _ha_palavra_nova(antes: list[str], depois: list[str]) -> bool:
    """Se ``depois`` tem palavra que não está em ``antes``. Cada uma vale uma vez.

    A sobra vem de um corte no meio de uma palavra, ou é a palavra nova, e então quase nada dela
    está no que sobrou de antes.
    """
    disponiveis = Counter(trecho for sobra in _sobras(antes, depois) for trecho in _trechos(sobra))
    for sobra in _sobras(depois, antes):
        seguidos = 0
        for trecho in _trechos(sobra):
            falta = disponiveis[trecho] <= 0
            disponiveis[trecho] -= 1
            seguidos = seguidos + 1 if falta else 0
            if seguidos == NOVOS_SEGUIDOS:
                return True
    return False


def _diferencas(antes: list[str], depois: list[str]) -> list[tuple[list[str], list[str]]]:
    """O que há num e no outro em cada ponto em que os dois diferem.

    Sem ``autojunk=False``, a palavra muito repetida não alinha nada, e repetir as que estão à
    vista juntaria a página inteira num ponto só.
    """
    pares = SequenceMatcher(None, antes, depois, autojunk=False).get_opcodes()
    return [(antes[a:b], depois[c:d]) for o_que, a, b, c, d in pares if o_que != "equal"]


def mostra_a_mais(pronta: str, original: str, *, em_ordem: bool) -> bool:
    """Se a página pronta tem uma palavra que a original não mostra.

    Em ordem, a palavra que falta num ponto não paga pela que aparece noutro: umas palavras soltas
    à vista não cobrem a frase escondida que se escreve com elas. Com revisão pendente a ordem muda
    num documento honesto, porque o texto movido está em dois lugares da página do original.
    """
    antes, depois = _palavras(original), _palavras(pronta)
    pontos = _diferencas(antes, depois) if em_ordem else [(antes, depois)]
    return any(_ha_palavra_nova(*ponto) for ponto in pontos)


def _tirado(antes: list[str], depois: list[str]) -> bool:
    """Se falta palavra em ``depois``. Uma data vale por outra, e a palavra pode ter-se partido.

    O sábado não tem "feira", e o aviso não pode depender do dia em que a pipe roda.
    """
    if "".join(antes) == "".join(depois):
        return False
    da_data = _DE_DATA - {"feira"}
    datas, novas = (sum(p in da_data for p in palavras) for palavras in (antes, depois))
    return datas > novas or not _DE_DATA.issuperset(antes)


def trechos_a_menos(pronta: str, original: str) -> int:
    """Em quantos pontos da original falta alguma palavra na pronta.

    Basta uma, de qualquer tamanho: um "não" a menos inverte a frase, e isto só vira ressalva. A
    ordem conta, porque a mesma palavra pode sair de uma frase e aparecer noutra.
    """
    return sum(_tirado(*ponto) for ponto in _diferencas(_palavras(original), _palavras(pronta)))
