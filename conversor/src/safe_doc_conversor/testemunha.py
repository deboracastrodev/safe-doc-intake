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
from itertools import accumulate, pairwise
from math import inf
from os.path import commonprefix

from .campos import DE_DATA

_LETRAS = re.compile(r"[^\W\d_]+")

_FOLGA = 1
"""Letras. O reconhecedor troca uma ou outra quando a linha muda de lugar."""

_PALAVRA = 4
"""Letras. Uma palavra menor só conta com as vizinhas."""

_EMENDAS = 2
"""Palavras no documento inteiro. O honesto sem revisão tem até duas, e uma ordem pede mais."""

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


def _sem_par(palavras: list[str], do_outro_lado: list[str]) -> list[list[str]]:
    """As palavras que o outro lado não tem, juntas as que se seguem.

    As de data não contam. A página pronta mostra a data gravada, e a do original, a de hoje.
    """
    pares = Counter(do_outro_lado)
    sobras: list[list[str]] = [[]]
    for palavra in palavras:
        if palavra in _DE_DATA or pares[palavra] > 0:
            pares[palavra] -= 1
            sobras.append([])
        else:
            sobras[-1].append(palavra)
    return [seguidas for seguidas in sobras if seguidas]


def _de_tras(palavras: list[str]) -> list[str]:
    return [palavra[::-1] for palavra in reversed(palavras)]


def _maior_comeco(texto: str, palavras: list[str]) -> tuple[int, int]:
    """Quantas letras do texto são o começo de alguma palavra, e depois de quantas letras ela vem.

    A linha pode quebrar no meio dela.
    """
    juntas = "".join(palavras)
    inicios = accumulate(map(len, palavras), initial=0)
    return max((len(commonprefix((texto, juntas[i : i + len(texto)]))), i) for i in inicios)


def _costuradas(antes: list[str], depois: list[str], desde: int) -> int:
    """Quantas palavras vão do meio de uma de ``antes`` ao meio de outra, com as mesmas letras."""
    pontas = set(accumulate(map(len, antes), initial=0))
    fins = list(accumulate(map(len, depois), initial=desde))
    return sum(
        not {inicio, fim} <= pontas and not pontas.isdisjoint(range(inicio + 1, fim))
        for inicio, fim in pairwise(fins)
    )


def _emendadas(antes: list[str], depois: list[str]) -> int | None:
    """Quantas palavras um corte só explica: a das duas pontas e as costuradas em cada lado.

    Nada, se ele não explica todas. A palavra que só quebra em outra linha não conta.
    """
    lados = [(antes, depois), (_de_tras(antes), _de_tras(depois))]
    letras = sum(map(len, depois))
    comecos = [_maior_comeco("".join(novas), velhas) for velhas, novas in lados]
    if sum(tamanho for tamanho, _ in comecos) < letras - _FOLGA:
        return None
    if comecos[1][0] > comecos[0][0]:
        lados.reverse()
        comecos.reverse()
    (velhas, novas), (tamanho, desde) = lados[0], comecos[0]
    inteiras = sum(fim <= tamanho for fim in accumulate(map(len, novas)))
    if inteiras == len(novas) and desde + letras not in accumulate(map(len, velhas)):
        inteiras -= 1  # a última palavra é só o começo de outra
    do_outro_lado = lados[1][1][: max(0, len(novas) - inteiras - 1)]
    return (
        _costuradas(velhas, novas[:inteiras], desde)
        + (inteiras < len(novas))
        + _costuradas(lados[1][0], do_outro_lado, comecos[1][1])
    )


def _emendas(antes: list[str], depois: list[str]) -> float:
    """Quantas palavras novas um corte explica neste ponto. Infinitas, se há uma sem explicação.

    O corte vai do meio de uma palavra ao meio de outra, e junta o começo de uma ao fim da outra.
    A palavra curta sozinha não basta, porque o número da página pode ser romano.
    """
    ao_contrario = _de_tras(antes)

    def sem_origem(texto: str) -> int:
        vem = _maior_comeco(texto, antes)[0] + _maior_comeco(texto[::-1], ao_contrario)[0]
        return max(0, len(texto) - vem)

    # Numa coluna estreita, a palavra vem em pedaços
    if (emendadas := _emendadas(antes, depois)) is not None:
        return emendadas if len("".join(depois)) >= _PALAVRA else 0
    curtas = [palavra for palavra in depois if len(palavra) < _PALAVRA]
    longas = [palavra for palavra in depois if len(palavra) >= _PALAVRA]
    if any(sem_origem(p) > _FOLGA for p in longas) or sum(map(sem_origem, curtas)) >= _PALAVRA:
        return inf
    return len(longas) + (len("".join(curtas)) >= _PALAVRA)


def _trechos(palavra: str) -> Iterator[str]:
    pontas = " " * (_TRECHO - 1)
    com_pontas = f"{pontas}{palavra}{pontas}"
    return (com_pontas[i : i + _TRECHO] for i in range(len(palavra) + _TRECHO - 1))


def _ha_trecho_novo(antes: list[str], depois: list[str]) -> bool:
    """Se quase nada de uma palavra de ``depois`` está no que falta de ``antes``, em ordem nenhuma.

    É a conta da página inteira. Cada trecho vale uma vez.
    """
    disponiveis = Counter(t for sobra in _sem_par(antes, depois) for t in _trechos("".join(sobra)))
    for sobra in _sem_par(depois, antes):
        seguidos = 0
        for trecho in _trechos("".join(sobra)):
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
    if not em_ordem:
        return _ha_trecho_novo(antes, depois)
    # Sem as de data, que separariam as palavras curtas de uma frase
    antes, depois = ([p for p in ps if p not in _DE_DATA] for ps in (antes, depois))
    return sum(_emendas(*ponto) for ponto in _diferencas(antes, depois)) > _EMENDAS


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
