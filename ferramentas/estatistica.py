"""As duas garantias da régua: a reamostragem por currículo e o limite exato de uma proporção.

O que a reamostragem não garante: com o que se conta em só um ou dois currículos, o intervalo sai
estreito demais, e um intervalo de zero a zero quer dizer só que nenhum caso foi visto.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable
from random import Random

REAMOSTRAGENS = 10_000
SEMENTE = 20261224
ALFA = 0.05

Estatistica = Callable[[dict], dict[str, float]]


def limpo(valor: float) -> float:
    """Sem o ruído da conta em ponto flutuante, que faria um empate parecer diferença."""
    return round(valor, 9)


def intervalos(
    por_curriculo: dict[str, Counter], estatistica: Estatistica, quantas: int = REAMOSTRAGENS
) -> dict[str, tuple[float, float]]:
    """O intervalo de 95% de cada estatística, reamostrando currículos inteiros."""
    somas = [soma for _, soma in sorted(por_curriculo.items())]
    colunas = {chave: [soma[chave] for soma in somas] for chave in set().union(*somas)}
    sorteio = Random(SEMENTE)  # noqa: S311
    achados = defaultdict(list)
    for _ in range(quantas):
        sorteados = sorteio.choices(range(len(somas)), k=len(somas))
        soma = {c: sum(map(coluna.__getitem__, sorteados)) for c, coluna in colunas.items()}
        for nome, valor in estatistica(soma).items():
            achados[nome].append(valor)
    # Em 40 partes iguais, o primeiro corte é o percentil 2,5, e o último, o 97,5
    cortes = {n: statistics.quantiles(v, n=40, method="inclusive") for n, v in achados.items()}
    return {nome: (limpo(corte[0]), limpo(corte[-1])) for nome, corte in cortes.items()}


def limite_inferior(acertos: int, casos: int) -> float:
    """O limite exato de 95%, unilateral, da proporção de acertos (Clopper-Pearson)."""

    def chance_de_tantos(p: float) -> float:
        parcelas = range(acertos, casos + 1)
        return math.fsum(math.comb(casos, k) * p**k * (1 - p) ** (casos - k) for k in parcelas)

    if not acertos:
        return 0.0
    baixo, alto = 0.0, 1.0
    for _ in range(50):
        meio = (baixo + alto) / 2
        baixo, alto = (baixo, meio) if chance_de_tantos(meio) > ALFA else (meio, alto)
    return baixo
