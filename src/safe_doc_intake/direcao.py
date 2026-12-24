"""Separa, num texto puro, a linha que a tela mostra em outra ordem.

Um caractere de direção do Unicode pode mostrar "Ignore" como "erongI". O que a pessoa lê aí depende
até da largura da janela, e por isso a linha não vai ao modelo. Quem diz se a ordem muda é uma
biblioteca, pelo algoritmo do Unicode (UAX 9), com a página da esquerda para a direita, que é como o
navegador abre um .txt (decisão 0009).
"""

from __future__ import annotations

import re
import unicodedata

from bidi import get_display

_FECHO = dict.fromkeys("\u202a\u202b\u202d\u202e", "\u202c") | dict.fromkeys(
    "\u2066\u2067\u2068", "\u2069"
)
_MARCAS = "\u061c\u070f\u200f"
_DE_DIRECAO = {*_FECHO, *_FECHO.values(), *_MARCAS}

_PALAVRA = re.compile(r"[\w\U0001f100-\U0001f1ff](?:\S*[\w\U0001f100-\U0001f1ff])?")
"""Da primeira à última letra ou algarismo, com a pontuação do meio: "1/11/2019". A faixa a mais é
a das letras dentro de um círculo ou quadrado."""


def _bem_formada(linha: str) -> str | None:
    """A linha como a biblioteca a entende igual ao navegador. Nulo se não há certeza disso.

    Ficam os formatos que aplicativo produz: um controle em volta de um nome ou telefone, ou um
    isolado com outro dentro. Fecho trocado, muitos níveis e separador de parágrafo no meio fazem
    cada programa mostrar uma ordem, e quem ataca escolheria um desses casos.
    """
    fica, abertos = [], []
    for caractere in linha:
        if caractere in _FECHO:
            if len(abertos) > 1 or "\u202c" in abertos:
                return None
            abertos.append(_FECHO[caractere])
        elif caractere in _FECHO.values():
            if not abertos and caractere == "\u202c":
                continue  # sobra de telefone copiado pela metade, que a tela ignora
            if not abertos or abertos.pop() != caractere:
                return None
        elif unicodedata.bidirectional(caractere) == "B":
            return None
        fica.append(caractere)
    return "".join(fica)


def _forma(caractere: str) -> str:
    if unicodedata.bidirectional(caractere) in ("R", "AL"):
        # O hebraico e o árabe se leem para a esquerda, e na tela a ordem deles é mesmo a contrária
        return " "
    if unicodedata.category(caractere) == "Cf":
        return ""
    return unicodedata.normalize("NFKC", caractere)


def _palavras(linha: str) -> list[str]:
    return _PALAVRA.findall("".join(map(_forma, linha)))


def _muda_de_ordem(linha: str) -> bool:
    if _DE_DIRECAO.isdisjoint(linha):
        return False
    linha = _bem_formada(linha)
    return linha is None or _palavras(get_display(linha, base_dir="L")) != _palavras(linha)


def separar(texto: str) -> tuple[str, int]:
    """O texto sem as linhas que a tela mostra em outra ordem, e quantas saíram.

    Sai a linha inteira: tirar só o trecho cola o que sobra, e monta frase que ninguém escreveu.
    """
    linhas = texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ficam = [linha for linha in linhas if not _muda_de_ordem(linha)]
    return "\n".join(ficam), len(linhas) - len(ficam)
