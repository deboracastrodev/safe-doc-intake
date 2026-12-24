"""O que, num texto puro, se lê na tela na mesma ordem em que está no arquivo.

Um caractere de direção do Unicode muda a ordem em que as letras aparecem, e o resultado depende
também do programa que mostra o arquivo. Aqui não se refaz esse cálculo (UAX 9): sai todo trecho em
que a ordem da tela pode ser outra.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from itertools import groupby

_PARA_A_ESQUERDA = {"\u202b", "\u202e", "\u2067"}
_ISOLADOS = {"\u2066", "\u2067", "\u2068"}
_ABREM = {"\u202a", "\u202d"} | _PARA_A_ESQUERDA | _ISOLADOS
_FECHA_TRECHO, _FECHA_ISOLADO = "\u202c", "\u2069"
_MARCAS = {"\u200f", "\u061c"}
"""Valem como uma letra da direita para a esquerda que não aparece, sem abrir nem fechar nada."""

_DE_DIRECAO = _ABREM | {_FECHA_TRECHO, _FECHA_ISOLADO} | _MARCAS

_FIM_DE_PARAGRAFO = re.compile("(?<=[\r\x1c-\x1e\x85\u2029])")
"""O Unicode encerra o controle aqui, e nem todo programa segue."""


def _para_a_esquerda(texto: str) -> Iterator[bool]:
    """Caractere a caractere, se há aberto um controle que manda escrever para a esquerda."""
    abertos, isolados = [("", False)], 0
    for caractere in texto:
        if caractere in _ABREM:
            abertos.append((caractere, abertos[-1][1] or caractere in _PARA_A_ESQUERDA))
            isolados += caractere in _ISOLADOS
        elif caractere == _FECHA_TRECHO and abertos[-1][0] not in {"", *_ISOLADOS}:
            abertos.pop()
        elif caractere == _FECHA_ISOLADO and isolados:
            while abertos.pop()[0] not in _ISOLADOS:
                pass
            isolados -= 1
        yield abertos[-1][1]


def _do_primeiro_ao_ultimo(linha: str) -> range:
    """Onde ficam os caracteres de direção da linha, com tudo o que há entre eles."""
    onde = [i for i, caractere in enumerate(linha) if caractere in _DE_DIRECAO]
    return range(onde[0], onde[-1] + 1) if onde else range(0)


def _so_da_direita(trecho: str) -> bool:
    """Nome em hebraico ou árabe é o uso legítimo destes caracteres, e fica."""
    return not any(unicodedata.bidirectional(c) in ("L", "EN", "AN") for c in trecho)


def _firme(linha: str, pagina_pode_virar: bool) -> str:
    inteira = _para_a_esquerda(linha)
    partida = (i for p in _FIM_DE_PARAGRAFO.split(linha) for i in _para_a_esquerda(p))
    soltos = _do_primeiro_ao_ultimo(linha) if pagina_pode_virar else range(0)
    incertos = [
        a or b or i in soltos for i, (a, b) in enumerate(zip(inteira, partida, strict=True))
    ]
    grupos = groupby(zip(incertos, linha, strict=True), key=lambda par: par[0])
    trechos = [(incerto, "".join(c for _, c in grupo)) for incerto, grupo in grupos]
    return "".join(t for incerto, t in trechos if not incerto or _so_da_direita(t))


def na_ordem_da_tela(texto: str) -> str:
    """O texto sem os trechos que a pessoa pode ver em outra ordem.

    Com letra da direita para a esquerda no documento, o programa pode virar a página toda, e aí
    qualquer caractere de direção troca pedaços da linha de lugar.
    """
    if _DE_DIRECAO.isdisjoint(texto):
        return texto
    pagina_pode_virar = any(unicodedata.bidirectional(c) in ("R", "AL") for c in texto)
    return "\n".join(_firme(linha, pagina_pode_virar) for linha in texto.split("\n"))
