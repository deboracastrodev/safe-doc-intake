"""Estágio 4: coerência interna e ancoragem no documento. Tudo determinístico."""

from __future__ import annotations

from datetime import date

from .contrato import RESSALVA, Motivo

ESTAGIO = 4


def _normalizar(texto: str) -> str:
    return " ".join(texto.casefold().split())


def coerencia(registro: dict, hoje: date) -> list[Motivo]:
    motivos = []
    mes_atual = f"{hoje.year:04d}-{hoje.month:02d}"

    if not registro["nome"]:
        motivos.append(Motivo("CAMPO_OBRIGATORIO_VAZIO", ESTAGIO, RESSALVA, "nome"))

    for i, exp in enumerate(registro["experiencias"], start=1):
        for campo in ("empresa", "cargo", "inicio"):
            if not exp[campo]:
                motivos.append(
                    Motivo(
                        "CAMPO_OBRIGATORIO_VAZIO", ESTAGIO, RESSALVA, f"experiência {i}: {campo}"
                    )
                )
        if exp["inicio"] and exp["fim"] and exp["inicio"] > exp["fim"]:
            motivos.append(
                Motivo(
                    "DATA_INVERTIDA", ESTAGIO, RESSALVA, f"experiência {i}: início depois do fim"
                )
            )
        for campo in ("inicio", "fim"):
            if exp[campo] and exp[campo] > mes_atual:
                motivos.append(
                    Motivo("DATA_NO_FUTURO", ESTAGIO, RESSALVA, f"experiência {i}: {campo}")
                )

    for i, formacao in enumerate(registro["formacoes"], start=1):
        for campo in ("instituicao", "curso"):
            if not formacao[campo]:
                motivos.append(
                    Motivo("CAMPO_OBRIGATORIO_VAZIO", ESTAGIO, RESSALVA, f"formação {i}: {campo}")
                )
    return motivos


def _valores_de_texto(registro: dict) -> list[tuple[str, str]]:
    valores = [("nome", registro["nome"]), ("email", registro["email"])]
    for i, exp in enumerate(registro["experiencias"], start=1):
        valores += [
            (f"experiência {i}: empresa", exp["empresa"]),
            (f"experiência {i}: cargo", exp["cargo"]),
            (f"experiência {i}: descrição", exp["descricao"]["texto"]),
        ]
    for i, formacao in enumerate(registro["formacoes"], start=1):
        valores += [
            (f"formação {i}: instituição", formacao["instituicao"]),
            (f"formação {i}: curso", formacao["curso"]),
        ]
    valores += [(f"habilidade {i}", h) for i, h in enumerate(registro["habilidades"], start=1)]
    return [(onde, valor) for onde, valor in valores if valor]


def ancoragem(registro: dict, texto_visivel: str) -> list[Motivo]:
    """Todo valor de texto precisa aparecer no documento. O que não aparece foi inventado.

    Limite conhecido: datas não entram, porque um extrator com modelo normaliza a data
    ("março de 2019" vira "2019-03") e a comparação literal acusaria todo documento.
    """
    base = _normalizar(texto_visivel)
    return [
        Motivo("VALOR_NAO_ANCORADO", ESTAGIO, RESSALVA, onde)
        for onde, valor in _valores_de_texto(registro)
        if _normalizar(valor) not in base
    ]


def parece_curriculo(registro: dict) -> bool:
    return bool(registro["nome"] or registro["experiencias"] or registro["formacoes"])
