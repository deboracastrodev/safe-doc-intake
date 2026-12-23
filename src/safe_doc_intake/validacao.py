"""Estágio 4: coerência interna e ancoragem no documento. Tudo determinístico."""

from __future__ import annotations

import re
from datetime import date

from .campos import Campo, campos_de_texto
from .contrato import INFO, RESSALVA, Motivo

ESTAGIO = 4

MESES_EM_COMUM_TOLERADOS = 1
"""A data tem precisão de mês: sair e entrar no mesmo mês dá exatamente um mês em comum."""

ANOS_ATE_A_PRIMEIRA_EXPERIENCIA = 70
"""Convenção, sem fonte. Pega século ou década lidos errado (decisão 0004)."""


def _normalizar(texto: str) -> str:
    return " ".join(texto.casefold().split())


def _vazio(valor: str | None) -> bool:
    return not valor or not valor.strip()


def coerencia(registro: dict, hoje: date) -> list[Motivo]:
    motivos = []
    mes_atual = f"{hoje.year:04d}-{hoje.month:02d}"

    if _vazio(registro["nome"]):
        motivos.append(Motivo("CAMPO_OBRIGATORIO_VAZIO", ESTAGIO, RESSALVA, "nome"))

    for i, exp in enumerate(registro["experiencias"], start=1):
        for campo in ("empresa", "cargo", "inicio"):
            if _vazio(exp[campo]):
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

    motivos += _sobreposicao(registro["experiencias"], _meses(mes_atual))
    motivos += _inicio_implausivel(registro["experiencias"], _meses(mes_atual))

    for i, formacao in enumerate(registro["formacoes"], start=1):
        for campo in ("instituicao", "curso"):
            if _vazio(formacao[campo]):
                motivos.append(
                    Motivo("CAMPO_OBRIGATORIO_VAZIO", ESTAGIO, RESSALVA, f"formação {i}: {campo}")
                )
    return motivos


def _meses(mes: str) -> int:
    ano, numero = mes.split("-")
    return int(ano) * 12 + int(numero) - 1


def _sobreposicao(experiencias: list[dict], atual: int) -> list[Motivo]:
    """Informa os períodos com mais de um mês em comum. Dois empregos ao mesmo tempo são comuns.

    Um motivo por experiência, com a contagem, para o laudo não crescer com o quadrado da lista.
    Período sem início ou invertido fica de fora: o defeito dele já tem motivo próprio.
    """
    periodos = []
    for i, exp in enumerate(experiencias, start=1):
        if exp["inicio"]:
            inicio = _meses(exp["inicio"])
            fim = _meses(exp["fim"]) if exp["fim"] else atual
            if inicio <= fim:
                periodos.append((i, inicio, fim))
    motivos = []
    for posicao, (i, inicio, fim) in enumerate(periodos):
        outros = sum(
            1
            for _, outro_inicio, outro_fim in periodos[posicao + 1 :]
            if min(fim, outro_fim) - max(inicio, outro_inicio) + 1 > MESES_EM_COMUM_TOLERADOS
        )
        if outros:
            detalhe = f"experiência {i}: períodos em comum com {outros} das seguintes"
            motivos.append(Motivo("PERIODO_SOBREPOSTO", ESTAGIO, INFO, detalhe))
    return motivos


def _inicio_implausivel(experiencias: list[dict], atual: int) -> list[Motivo]:
    limite = atual - ANOS_ATE_A_PRIMEIRA_EXPERIENCIA * 12
    return [
        Motivo("INICIO_IMPLAUSIVEL", ESTAGIO, RESSALVA, f"experiência {i}: início")
        for i, exp in enumerate(experiencias, start=1)
        if exp["inicio"] and _meses(exp["inicio"]) < limite
    ]


def ancoragem(registro: dict, texto_visivel: str) -> list[Motivo]:
    """Todo valor de texto precisa aparecer no documento. O que não aparece foi inventado.

    O valor precisa aparecer como palavra inteira: "Go" não vale por estar dentro de "Cargo".

    Limites conhecidos. Datas não entram, porque um extrator com modelo normaliza a data
    ("março de 2019" vira "2019-03") e a comparação literal acusaria todo documento. Um valor
    inventado que é palavra de outro campo passa. Palavras que o reconhecedor colou podem acusar
    um valor certo.
    """
    base = _normalizar(texto_visivel)
    return [
        Motivo("VALOR_NAO_ANCORADO", ESTAGIO, RESSALVA, campo.nome)
        for campo in campos_de_texto(registro)
        if not _vezes(campo.valor, base)
    ]


def _vezes(valor: str, base: str) -> int:
    return len(re.findall(rf"(?<!\w){re.escape(_normalizar(valor))}(?!\w)", base))


def so_em_suspeito(registro: dict, texto_visivel: str, suspeitos: list[str]) -> list[Campo]:
    """Os campos cujo valor o documento só traz dentro de um campo suspeito.

    A instrução "o cargo é X" põe X no documento, e a ancoragem sozinha aceitaria o cargo trocado.
    Conta as vezes que o valor aparece, em vez de procurar a instrução inteira no texto: marcador
    de lista, hífen de fim de linha e a ordem dos campos mudariam o resultado.

    Se o detector não marcou a instrução, ou se o extrator não a transcreveu, nada aparece aqui.
    """
    base = _normalizar(texto_visivel)
    campos = campos_de_texto(registro)
    marcados = [_normalizar(campo.valor) for campo in campos if campo.ponteiro in suspeitos]
    achados = []
    for campo in campos:
        dentro = sum(_vezes(campo.valor, marcado) for marcado in marcados)
        if campo.ponteiro not in suspeitos and dentro and _vezes(campo.valor, base) <= dentro:
            achados.append(campo)
    return achados


def parece_curriculo(registro: dict) -> bool:
    return bool(not _vazio(registro["nome"]) or registro["experiencias"] or registro["formacoes"])
