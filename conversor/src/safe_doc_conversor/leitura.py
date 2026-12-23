"""Ordem de leitura: das caixas que o reconhecedor devolve às linhas, coluna por coluna."""

from __future__ import annotations

from statistics import median
from typing import NamedTuple

import numpy

AFASTAMENTO = 1.5
"""Vão entre duas caixas, em alturas de texto. Até aqui é a mesma linha; mais que isso é coluna."""

LINHAS_SEGUIDAS = 3
"""Cada coluna tem ao menos um trecho com tantas linhas, uma logo abaixo da outra. A data alinhada
à direita aparece uma vez por experiência e não forma esse trecho."""

PASSO = 2.5
"""Distância máxima entre os topos de duas linhas seguidas, em alturas de texto."""

ALINHADAS = 0.8
"""Se tantas linhas da esquerda têm par na mesma altura à direita, são rótulos de uma tabela."""

MAXIMO_DE_CAIXAS = 1000
"""Numa página com mais caixas, as colunas não são procuradas: a busca cresce com o quadrado."""


class Caixa(NamedTuple):
    esquerda: float
    topo: float
    direita: float
    base: float

    @property
    def altura(self) -> float:
        return self.base - self.topo

    @property
    def meio(self) -> float:
        return (self.topo + self.base) / 2


Trecho = tuple[Caixa, str]


def endireitar(cantos: numpy.ndarray) -> list[Caixa]:
    """As caixas com a página no prumo. Numa página torta, a caixa larga invade a linha vizinha.

    ``cantos`` traz quatro pontos por caixa, a começar pelo de cima à esquerda, em sentido horário.
    """
    base = cantos[:, 1] - cantos[:, 0]
    lado = cantos[:, 3] - cantos[:, 0]
    larguras, alturas = numpy.hypot(*base.T), numpy.hypot(*lado.T)
    largas = base[larguras > 3 * alturas]
    if len(largas):
        angulo = numpy.median(numpy.arctan2(largas[:, 1], largas[:, 0]))
        seno, cosseno = numpy.sin(angulo), numpy.cos(angulo)
        cantos = cantos @ numpy.array([[cosseno, -seno], [seno, cosseno]])
    minimos, maximos = cantos.min(axis=1).tolist(), cantos.max(axis=1).tolist()
    return [Caixa(*a, *b) for a, b in zip(minimos, maximos, strict=True)]


def _vertical(caixa: Caixa, texto: str) -> bool:
    """Texto girado. A altura dele não é a altura da letra, e não serve para medir vão."""
    return len(texto) > 2 and caixa.altura > 1.5 * (caixa.direita - caixa.esquerda)


def _mesma_altura(a: Caixa, b: Caixa) -> bool:
    comum = min(a.base, b.base) - max(a.topo, b.topo)
    return comum > 0.5 * min(a.altura, b.altura)


def _tem_linhas_seguidas(lado: list[Trecho], altura: float, quantas: int = LINHAS_SEGUIDAS) -> bool:
    seguidas, anterior = 0, None
    for caixa, _ in lado:
        if anterior and _mesma_altura(anterior, caixa):
            continue
        perto = anterior and caixa.topo - anterior.topo <= PASSO * altura
        seguidas = seguidas + 1 if perto else 1
        if seguidas == quantas:
            return True
        anterior = caixa
    return False


def _e_coluna_curta(esquerda: list[Trecho], direita: list[Trecho], altura: float) -> bool:
    """Duas linhas à direita bastam se metade delas não casa em altura com nenhuma da esquerda.

    A data alinhada à direita casa sempre com a linha a que pertence.
    """
    meios = [caixa.meio for caixa, _ in esquerda]
    soltas = sum(all(abs(c.meio - m) >= altura / 4 for m in meios) for c, _ in direita)
    return 2 * soltas >= len(direita) and _tem_linhas_seguidas(direita, altura, 2)


def _sao_rotulos(esquerda: list[Trecho], direita: list[Trecho], altura: float) -> bool:
    meios = [caixa.meio for caixa, _ in direita]
    com_par = sum(any(abs(c.meio - m) < altura / 4 for m in meios) for c, _ in esquerda)
    return com_par >= ALINHADAS * len(esquerda)


def _partir(trechos: list[Trecho], corte: float, altura: float) -> tuple[int, int] | None:
    """O maior pedaço da página, de cima para baixo, em que o corte separa duas colunas.

    ``corte`` é onde a coluna da direita começa. Uma caixa que o atravessa encerra o pedaço.
    """
    calha = AFASTAMENTO * altura
    melhor, inicio = None, 0
    for fim in range(len(trechos) + 1):
        if fim < len(trechos):
            caixa = trechos[fim][0]
            if caixa.esquerda >= corte or caixa.direita <= corte - calha:
                continue
        esquerda = [t for t in trechos[inicio:fim] if t[0].esquerda < corte]
        direita = [t for t in trechos[inicio:fim] if t[0].esquerda >= corte]
        if (
            (melhor is None or fim - inicio > melhor[1] - melhor[0])
            and _tem_linhas_seguidas(esquerda, altura)
            and (
                _tem_linhas_seguidas(direita, altura) or _e_coluna_curta(esquerda, direita, altura)
            )
            and not _sao_rotulos(esquerda, direita, altura)
        ):
            melhor = (inicio, fim)
        inicio = fim + 1
    return melhor


def _colunas(trechos: list[Trecho]) -> list[list[Trecho]]:
    """Os blocos na ordem de leitura: o que vem acima, cada coluna, o que vem abaixo."""
    if not LINHAS_SEGUIDAS + 2 <= len(trechos) <= MAXIMO_DE_CAIXAS:
        return [trechos]
    altura = median(caixa.altura for caixa, _ in trechos)
    cortes: list[float] = []
    for esquerda in sorted(caixa.esquerda for caixa, _ in trechos):
        if not cortes or esquerda - cortes[-1] > altura:
            cortes.append(esquerda)
    achados = [(p, c) for c in cortes if (p := _partir(trechos, c, altura))]
    if not achados:
        return [trechos]
    (inicio, fim), corte = max(achados, key=lambda achado: achado[0][1] - achado[0][0])
    meio = trechos[inicio:fim]
    partes = (
        trechos[:inicio],
        [t for t in meio if t[0].esquerda < corte],
        [t for t in meio if t[0].esquerda >= corte],
        trechos[fim:],
    )
    return [bloco for parte in partes if parte for bloco in _colunas(parte)]


def _linhas_do_bloco(trechos: list[Trecho]) -> list[str]:
    """De cima para baixo e, na mesma altura, da esquerda para a direita.

    O detector às vezes parte uma linha em duas caixas vizinhas, que aqui voltam a ser uma.
    """
    fileiras: list[list[Trecho]] = []
    for trecho in trechos:
        if fileiras and _mesma_altura(fileiras[-1][0][0], trecho[0]):
            fileiras[-1].append(trecho)
        else:
            fileiras.append([trecho])

    linhas = []
    for fileira in fileiras:
        anterior = None
        for caixa, texto in sorted(fileira):
            if anterior and caixa.esquerda - anterior.direita < AFASTAMENTO * caixa.altura:
                linhas[-1] += f" {texto}"
            else:
                linhas.append(texto)
            anterior = caixa
    return linhas


def linhas_em_ordem(caixas: list[Caixa], textos: list[str]) -> list[str]:
    """As linhas da página, uma coluna de cada vez. Texto girado vai para o fim, linha a linha."""
    trechos = sorted(zip(caixas, textos, strict=True), key=lambda trecho: trecho[0].topo)
    girados = [texto for caixa, texto in trechos if _vertical(caixa, texto)]
    deitados = [trecho for trecho in trechos if not _vertical(*trecho)]
    return [linha for bloco in _colunas(deitados) for linha in _linhas_do_bloco(bloco)] + girados
