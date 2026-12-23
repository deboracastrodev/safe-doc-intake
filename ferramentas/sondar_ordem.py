"""Sonda a ordem de leitura do conversor em caixas sorteadas, sem o reconhecedor.

Uso: uv run --project conversor python ferramentas/sondar_ordem.py
Determinístico: a mesma versão dá os mesmos números, citados na decisão 0007.
"""

from __future__ import annotations

import random
from collections.abc import Callable

import numpy

from safe_doc_conversor.leitura import endireitar, linhas_em_ordem

PAGINAS = 400
ALTURA = 12
GIRO_MAXIMO = 3

Caixas = list[tuple[float, float, float, float]]
"""Na ordem em que devem ser lidas."""

sorteio = random.Random(20261223)  # noqa: S311


def _passo() -> float:
    return sorteio.uniform(16, 21)


def _coluna(x: float, y: float, linhas: int, largura: float, passo: float, minimo=0.3) -> Caixas:
    """Linhas de largura variada, com um espaço em branco de vez em quando."""
    caixas = []
    for i in range(linhas):
        if i and sorteio.random() < 0.15:
            y += passo
        topo, base = y + sorteio.uniform(-0.6, 0.6), y + ALTURA + sorteio.uniform(-0.6, 0.6)
        caixas.append((x, topo, x + largura * sorteio.uniform(minimo, 1), base))
        y += passo
    return caixas


def uma_coluna() -> Caixas:
    return _coluna(50, 60, sorteio.randint(5, 40), 480, _passo())


def _duas_colunas(minimo: float, *, mesmo_passo: bool) -> Caixas:
    passo, largura, desce = _passo(), sorteio.uniform(130, 300), 0.0
    outro = passo
    if not mesmo_passo:
        outro *= sorteio.choice([sorteio.uniform(0.78, 0.95), sorteio.uniform(1.06, 1.25)])
        desce = sorteio.uniform(-8, 40)
    x = 50 + largura + sorteio.uniform(20, 60)
    direita = (sorteio.randint(6, 30), sorteio.uniform(130, 230))
    return [
        *_coluna(50, 60, sorteio.randint(8, 30), largura, passo, minimo),
        *_coluna(x, 60 + desce, *direita, outro, minimo),
    ]


def coluna_curta() -> Caixas:
    """A direita só tem duas ou três linhas, como em currículo sem formação."""
    passo = _passo()
    outro = passo * sorteio.choice([sorteio.uniform(0.78, 0.9), sorteio.uniform(1.1, 1.25)])
    esquerda = _coluna(50, 60, sorteio.randint(8, 30), 220, passo)
    y, direita = 60 + sorteio.choice([0, sorteio.uniform(0, 200)]), []
    for _ in range(sorteio.randint(2, 3)):
        direita.append((330, y, 330 + sorteio.uniform(60, 200), y + ALTURA))
        y += outro
    ultima = esquerda[-1][3]
    return [*esquerda, *(caixa for caixa in direita if caixa[1] < ultima)]


def data_a_direita() -> Caixas:
    caixas, y, passo = [], 60.0, _passo()
    for _ in range(sorteio.randint(2, 7)):
        for i in range(sorteio.randint(2, 6)):
            caixas.append((50, y, 50 + sorteio.uniform(60, 350), y + ALTURA))
            if i == 0:
                caixas.append((sorteio.uniform(460, 480), y, 550, y + ALTURA))
            y += passo
        y += passo * sorteio.choice([0, 0.5, 1])
    return caixas


def rotulo_e_valor() -> Caixas:
    caixas, y, passo = [], 60.0, _passo()
    for _ in range(sorteio.randint(4, 14)):
        caixas.append((50, y, 50 + sorteio.uniform(30, 100), y + ALTURA))
        for _ in range(sorteio.choice([1, 1, 1, 2, 4])):
            caixas.append((180, y, 180 + sorteio.uniform(60, 350), y + ALTURA))
            y += passo
    return caixas


LAYOUTS: dict[str, Callable[[], Caixas]] = {
    "uma coluna": uma_coluna,
    "data à direita": data_a_direita,
    "rótulo e valor": rotulo_e_valor,
    "duas colunas, passo próprio": lambda: _duas_colunas(0.3, mesmo_passo=False),
    "duas colunas cheias, passo próprio": lambda: _duas_colunas(0.85, mesmo_passo=False),
    "duas colunas, linhas na mesma altura": lambda: _duas_colunas(0.3, mesmo_passo=True),
    "duas colunas, direita curta": coluna_curta,
}


def _em_ordem(caixas: Caixas) -> bool:
    angulo = numpy.radians(sorteio.uniform(-GIRO_MAXIMO, GIRO_MAXIMO))
    seno, cosseno = numpy.sin(angulo), numpy.cos(angulo)
    cantos = numpy.array([[(e, t), (d, t), (d, b), (e, b)] for e, t, d, b in caixas])
    tortos = cantos @ numpy.array([[cosseno, seno], [-seno, cosseno]])
    nomes = [str(i) for i in range(len(caixas))]
    return linhas_em_ordem(endireitar(tortos), nomes) == nomes


if __name__ == "__main__":
    for nome, sortear in LAYOUTS.items():
        print(f"{nome}: {sum(_em_ordem(sortear()) for _ in range(PAGINAS))} de {PAGINAS}")
