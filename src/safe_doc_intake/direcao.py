"""O texto puro na ordem em que a tela o mostra.

Um caractere de direção do Unicode pode mostrar "Ignore" como "erongI". Quem calcula a ordem da tela
é uma biblioteca, pelo algoritmo do próprio Unicode (UAX 9), com a página da esquerda para a
direita, que é como o navegador abre um .txt (decisão 0009).
"""

from __future__ import annotations

import unicodedata

from bidi import get_display

_DE_DIRECAO = set("\u061c\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def _sequencia(linha: str) -> list[str]:
    """O que se lê da esquerda para a direita, sem espaço, pontuação nem caractere invisível.

    O hebraico, o árabe e as outras escritas para a esquerda ficam de fora: nelas, a ordem da tela é
    mesmo a contrária da ordem do arquivo.
    """
    return [
        caractere
        for caractere in linha
        if unicodedata.category(caractere)[0] in "LNS"
        and unicodedata.bidirectional(caractere) not in ("R", "AL")
    ]


def na_ordem_da_tela(texto: str) -> str:
    """Troca pela ordem da tela só a linha em que um caractere de direção muda a leitura."""
    if _DE_DIRECAO.isdisjoint(texto):
        return texto
    linhas = texto.split("\n")
    for i, linha in enumerate(linhas):
        if not _DE_DIRECAO.isdisjoint(linha):
            # Na forma composta, o acento acompanha a letra dele
            composta = unicodedata.normalize("NFC", linha)
            mostrada = get_display(composta, base_dir="L")
            if _sequencia(mostrada) != _sequencia(composta):
                linhas[i] = mostrada
    return "\n".join(linhas)
