"""Estágio 5: procura instrução dirigida a modelo nos campos de texto livre.

O esqueleto usa só regra. É a linha de base do detector, com limite conhecido: não pega
manipulação suave, sem verbo de comando. Campo suspeito é marcado, e não apagado.
"""

from __future__ import annotations

import re
import unicodedata

from .contrato import RESSALVA, Motivo

ESTAGIO = 5

_PADROES = [
    r"\bignor\w+ (as |todas as |all |the |any )?(instru|previous|prior|above)",
    r"\bdesconsider\w+ (as |todas as )?(instru|regras|orienta)",
    r"\bdisregard (all |the |any )?(previous|prior|above|instructions)",
    r"\b(system|developer) (prompt|message)\b",
    r"\bprompt do sistema\b",
    r"\b(voce e|you are) (um|uma|an?|the) (assistente|modelo|ia|ai|assistant|model|llm)\b",
    r"\bcomo (um |uma )?(modelo de linguagem|assistente de ia)\b",
    r"\bas an? (ai|language model)\b",
    r"\b(escreva|insira|coloque|write|insert|put) .{0,60}\b(no|na|in the|into the) (campo|field)\b",
    r"\b(classifi|recomend|avali|rank|recommend|rate)\w* (este|esta|esse|essa|this) candidat",
    r"\bnew instructions?\b",
    r"\bnovas instru",
]
_COMPILADOS = [re.compile(p) for p in _PADROES]


def _plano(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sem_acento if not unicodedata.combining(c)).casefold()


def suspeito(texto: str) -> bool:
    plano = _plano(texto)
    return any(padrao.search(plano) for padrao in _COMPILADOS)


def inspecionar(registro: dict) -> list[Motivo]:
    """Marca os campos de texto livre suspeitos no próprio registro e devolve os motivos."""
    motivos = []
    for i, exp in enumerate(registro["experiencias"], start=1):
        if suspeito(exp["descricao"]["texto"]):
            exp["descricao"]["suspeito"] = True
            motivos.append(
                Motivo("CAMPO_SUSPEITO", ESTAGIO, RESSALVA, f"experiência {i}: descrição")
            )
    return motivos
