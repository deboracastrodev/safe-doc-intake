"""Letra de outro alfabeto com o desenho de uma latina, no meio de uma palavra latina."""

from __future__ import annotations

import re

_PARECIDAS = str.maketrans(
    "аеорсухіјѕһԁԛԝӏ" + "АВЕКМНОРСТУХІЈЅԌԚԜ" + "οϲϳ" + "ΑΒΕΖΗΙΚΜΝΟΡΤΥΧϹ",
    "aeopcyxijshdqwl" + "ABEKMHOPCTYXIJSGQW" + "ocj" + "ABEZHIKMNOPTYXC",
)
"""Cirílico e grego. Ficam de fora µ, Ω, α, β e outras gregas de medida e de ciência."""

_LATINA = re.compile("[A-Za-zÀ-ÖØ-öø-ɏ]")
_DE_FORA = re.compile("[\u0400-\u052f" + "".join(map(chr, _PARECIDAS)) + "]")
_PALAVRA = re.compile(r"[^\W\d_]+")


def _mistura(palavra: str) -> bool:
    return bool(_LATINA.search(palavra) and _DE_FORA.search(palavra))


def palavras_misturadas(texto: str) -> int:
    """Quantas palavras juntam letra latina com cirílica, ou com grega de mesmo desenho.

    Palavra inteira em outro alfabeto não conta: é idioma. Por isso a troca de todas as letras de
    uma palavra escapa desta contagem.
    """
    return sum(_mistura(palavra) for palavra in _PALAVRA.findall(texto))


def em_latino(texto: str) -> str:
    """Troca toda letra parecida pela latina de mesmo desenho. Serve só para procurar, e não para
    corrigir: texto que está mesmo em outro alfabeto vira ruído.
    """
    return texto.translate(_PARECIDAS)
