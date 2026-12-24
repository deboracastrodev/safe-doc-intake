"""Separa, num texto puro, a linha que a tela pode mostrar em outra ordem.

Um caractere de direção do Unicode pode mostrar "Ignore" como "erongI". A regra não imita a tela.
Numa página da esquerda para a direita, o algoritmo do Unicode (UAX 9) só troca letra latina de
lugar se a linha tem um controle para a esquerda, ou uma abertura de trecho junto de letra que se lê
para esse lado. A linha assim não vai ao modelo, mesmo que a ordem não mude.

A exceção é o controle em volta do único trecho em hebraico ou árabe da linha, como aplicativos
copiam nome de pessoa. Ali cada letra aparece onde apareceria sem o controle (decisão 0009).
"""

from __future__ import annotations

import re
import unicodedata

# O algoritmo só olha a classe de cada caractere. A linha vira um sinal por caractere, e a regra se
# lê nos sinais: "L" é letra latina, "h" é hebraico, "a" é árabe.
_CONTROLES = {
    "\u202a": "e",  # abre trecho para a direita
    "\u202b": "E",  # abre trecho para a esquerda
    "\u202c": ")",
    "\u2066": "i",  # abre isolado para a direita
    "\u2068": "i",  # abre isolado na direção da primeira letra
    "\u2067": "I",  # abre isolado para a esquerda
    "\u2069": "]",
    "\u202d": "e",  # força a direita, e vira o hebraico
    "\u202e": "F",  # força a esquerda
    "\u200e": "d",  # marca para a direita
    "\u200f": "M",  # marca para a esquerda
    "\u061c": "A",  # marca árabe
    "\u070f": "S",  # marca de abreviação siríaca
}
_CLASSES = {"L": "L", "R": "h", "AL": "a", "AN": "n", "": "n", "NSM": "", "BN": ""}
"""Vazia é a letra que este Python não conhece. Fica sem sinal o que não conta para a ordem: o
acento, que segue a letra dele, e o invisível que liga ou separa letras."""
_CLASSES |= dict.fromkeys(("WS", "ON", "ES", "CS"), ".")

_PARA_A_ESQUERDA = frozenset("EIFMAS")
_ABERTURAS = frozenset("ei")
_LIDOS_PARA_A_ESQUERDA = frozenset("han")
_OS_OUTROS = "".join({"x", *_CONTROLES.values(), *_CLASSES.values()} - _LIDOS_PARA_A_ESQUERDA)

_TRECHO = "[ha](?:[ha.]*[ha])?"
# Sem o "(?<!M)", cada marca de uma fila longa recomeçaria a busca, e o tempo iria ao quadrado
_MARCA_ENCOSTADA = re.compile("(?<=[ha])M+|(?<!M)M+(?=[ha])|(?<=a)A+|(?<!A)A+(?=a)")
_UM_TRECHO_SO = re.compile(rf"([^han]*?)(?:E{_TRECHO}\)|[iI]{_TRECHO}\]|{_TRECHO})([^han]*)")


def _sinal(caractere: str) -> str:
    if caractere in _CONTROLES:
        return _CONTROLES[caractere]
    if unicodedata.category(caractere) in ("Ps", "Pe"):  # a outra metade pode estar fora do trecho
        return "x"
    return _CLASSES.get(unicodedata.bidirectional(caractere), "x")


def _pode_mudar(linha: str) -> bool:
    if _CONTROLES.keys().isdisjoint(linha):
        return False
    sinais = "".join(map(_sinal, linha))
    if so_um := _UM_TRECHO_SO.fullmatch(_MARCA_ENCOSTADA.sub("", sinais)):
        antes, depois = so_um.groups()
        sinais = f"{antes}h{depois}"
    if not _PARA_A_ESQUERDA.isdisjoint(sinais):
        return True
    if not _ABERTURAS.isdisjoint(sinais):
        return not _LIDOS_PARA_A_ESQUERDA.isdisjoint(sinais)
    # Entre letras hebraicas, a marca para a direita também as mostra ao contrário
    return any("d" in trecho.strip(_OS_OUTROS) for trecho in sinais.split("L"))


def separar(texto: str) -> tuple[str, int]:
    """O texto sem as linhas de ordem incerta, e quantas saíram.

    Sai a linha inteira, porque tirar só o trecho cola o que sobra e monta frase que ninguém
    escreveu. Pelo mesmo motivo fica uma linha vazia no lugar.
    """
    linhas = texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    incertas = [_pode_mudar(linha) for linha in linhas]
    ficam = ["" if sai else linha for linha, sai in zip(linhas, incertas, strict=True)]
    return "\n".join(ficam), sum(incertas)
