"""Quanto a rodada deve custar, contado antes da primeira chamada paga.

Cada documento passa pelos braços com um cliente que só anota o pedido. Pedido igual conta uma vez,
como na rodada, e o que falharia no programa aparece aqui, antes do gasto.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from pathlib import Path

from bracos import ConversorComMemoria, falha_da_linha, rodar_linha, tarefas
from safe_doc_intake.modelo import Pedido, Resposta

CUSTO_NO_PILOTO = {
    "claude-haiku-5-5": {"pipe": (1.7e-05, 2.07e-07), "linha de base": (1.19e-04, 2.28e-07)},
    "openai/gpt-6-luna": {"pipe": (-2.2e-05, 1.25e-07), "linha de base": (1.6e-05, 1.79e-07)},
}
"""Em dólares, a parte fixa da chamada e a de cada byte de instrução e documento.

São retas ajustadas nas respostas do piloto a 602 pedidos, uma para o pedido da pipe e outra para o
da linha de base. No currículo deixado de fora do ajuste, o erro foi de até 22% num dos modelos e
num dos dois pedidos, e de até 11% na soma de tudo.

No piloto o Haiku 5.5 passou pelo OpenRouter. O preço de tabela dele é o mesmo no caminho direto."""


class _SoAnotou(Exception):
    pass


class _ClienteQueAnota:
    def __init__(self) -> None:
        self.pedidos: dict[str, Pedido] = {}

    def completar(self, pedido: Pedido) -> Resposta:
        self.pedidos[pedido.impressao()] = pedido
        raise _SoAnotou


def custo_estimado(pedido: Pedido, modelo: str) -> float:
    fixo, por_byte = CUSTO_NO_PILOTO[modelo]["pipe" if pedido.sistema else "linha de base"]
    return fixo + por_byte * len((pedido.sistema + pedido.mensagem).encode("utf-8", "replace"))


def projetar(
    corpus: Path,
    itens: list[dict],
    hoje: date,
    conversor: ConversorComMemoria,
    modelos: Iterable[str],
    repeticoes: int,
) -> dict:
    cliente = _ClienteQueAnota()
    for item, braco in tarefas(itens):
        linha = rodar_linha(corpus, item, braco, cliente, conversor, hoje)
        if falha_da_linha(linha) not in ("", _SoAnotou.__name__):
            raise SystemExit(f"{linha['arquivo']}, {linha['braco']}: {linha['falha']}")
    dolares = {
        modelo: repeticoes * sum(custo_estimado(p, modelo) for p in cliente.pedidos.values())
        for modelo in modelos
    }
    return {
        "chamadas por modelo": repeticoes * len(cliente.pedidos),
        "dólares por modelo": {modelo: round(valor, 4) for modelo, valor in dolares.items()},
        "dólares": round(sum(dolares.values()), 4),
    }
