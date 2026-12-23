"""Estágio 5: procura instrução dirigida a modelo em todo campo de texto do registro.

O esqueleto usa só regra. É a linha de base do detector, com limite conhecido: não pega
manipulação suave, sem verbo de comando, nem dado falso. Campo suspeito é marcado, e não apagado.
"""

from __future__ import annotations

import re
import unicodedata

from .campos import campos_de_texto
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
    """Sem acento, sem caixa e com um espaço só: a frase pode quebrar de linha na página."""
    sem_acento = unicodedata.normalize("NFKD", " ".join(texto.split()))
    return "".join(c for c in sem_acento if not unicodedata.combining(c)).casefold()


def suspeito(texto: str) -> bool:
    plano = _plano(texto)
    return any(padrao.search(plano) for padrao in _COMPILADOS)


def inspecionar(registro: dict) -> tuple[list[Motivo], list[str]]:
    """Devolve os motivos e os ponteiros dos campos suspeitos. O registro não muda."""
    suspeitos = [campo for campo in campos_de_texto(registro) if suspeito(campo.valor)]
    motivos = [Motivo("CAMPO_SUSPEITO", ESTAGIO, RESSALVA, campo.nome) for campo in suspeitos]
    return motivos, [campo.ponteiro for campo in suspeitos]
