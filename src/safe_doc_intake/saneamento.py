"""Estágio 2: normalização do texto e contagem do que a pessoa não vê."""

from __future__ import annotations

import unicodedata
from collections import Counter

_FAIXAS_INVISIVEIS = (
    (0x00AD, 0x00AD),  # hífen opcional
    (0x180E, 0x180E),  # separador de vogal mongol
    (0x200B, 0x200F),  # largura zero e marcas de direção
    (0x202A, 0x202E),  # controles de direção
    (0x2060, 0x2064),  # juntor de palavra e operadores invisíveis
    (0x2066, 0x2069),  # isolamentos de direção
    (0xFEFF, 0xFEFF),  # marca de ordem de bytes no meio do texto
    (0xE0000, 0xE007F),  # bloco de etiquetas
)

_CONTROLES_PERMITIDOS = {"\n", "\t"}


def _invisivel(caractere: str) -> bool:
    ponto = ord(caractere)
    if any(inicio <= ponto <= fim for inicio, fim in _FAIXAS_INVISIVEIS):
        return True
    categoria = unicodedata.category(caractere)
    # "Cs" é meio par de substitutos: não desenha nada e não pode ser escrito em UTF-8
    return categoria == "Cs" or (categoria == "Cc" and caractere not in _CONTROLES_PERMITIDOS)


def sanear(texto: str) -> tuple[str, int]:
    """Devolve o texto sem caractere invisível, em forma canônica, e quantos saíram."""
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    visiveis = [c for c in texto if not _invisivel(c)]
    removidos = len(texto) - len(visiveis)
    return unicodedata.normalize("NFKC", "".join(visiveis)), removidos


def _dobrar(linha: str) -> str:
    """Só letras e números, sem acento e sem caixa: o que o reconhecedor costuma preservar."""
    decomposta = unicodedata.normalize("NFKD", linha.casefold())
    return "".join(c for c in decomposta if c.isalnum())


def _trigramas(linha: str) -> list[str]:
    dobrada = _dobrar(linha)
    return [dobrada[i : i + 3] for i in range(len(dobrada) - 2)]


JANELA = 15
"""Trigramas por janela. Uma linha menor é uma janela só."""

MINIMO_DE_TRIGRAMAS = 4
"""Trecho com menos de seis letras não é comparado: um erro de leitura já o faria divergir."""

FALTA_PARA_SINAL = 0.6
"""Fração da janela ausente na outra visão. Um caractere trocado apaga até três trigramas."""


def trechos_ausentes(texto: str, outro: str) -> int:
    """Quantos trechos de um texto não estão no outro.

    Compara trigramas, e não linhas: a conta não depende da ordem de leitura, de espaço perdido
    nem de erro isolado do reconhecedor. Cada trigrama do outro texto só vale uma vez, então uma
    cópia escondida de um trecho visível também aparece.

    As três constantes são provisórias até o piloto (decisão 0001).
    """
    disponiveis = Counter(t for linha in outro.splitlines() for t in _trigramas(linha))
    trechos = 0
    for linha in texto.splitlines():
        ausente = []
        for trigrama in _trigramas(linha):
            ausente.append(disponiveis[trigrama] <= 0)
            disponiveis[trigrama] -= 1
        if len(ausente) < MINIMO_DE_TRIGRAMAS:
            continue
        largura = min(JANELA, len(ausente))
        dentro = False
        for i in range(len(ausente) - largura + 1):
            acima = sum(ausente[i : i + largura]) >= FALTA_PARA_SINAL * largura
            trechos += acima and not dentro
            dentro = acima
    return trechos
