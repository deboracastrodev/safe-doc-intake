"""Currículos sintéticos variados, com o gabarito conhecido por construção.

Pessoas, empresas e instituições são combinações sorteadas de listas pequenas, e não vêm de
documento nenhum. O endereço de e-mail usa o domínio reservado ``.test``. A mesma semente devolve
sempre os mesmos currículos, e os primeiros não mudam quando se pede uma quantidade maior.

A partir de ``PRIMEIRO_DA_MEDICAO`` o currículo é da medição e usa outro vocabulário, que a pipe
não pode ter lido antes. Teste, sondagem e piloto ficam com os de número menor.
"""

from __future__ import annotations

import random
import unicodedata

import vocabulario
import vocabulario_da_medicao

SEMENTE = 20261223
ULTIMO_MES = 2026 * 12 + 10
"""Novembro de 2026, contado em meses. O manifesto fixa a data de hoje em dezembro."""

PRIMEIRO_DA_MEDICAO = 300


def numeros_da_sondagem(argumentos: list[str], padrao: tuple[int, int]) -> range:
    """Os currículos pedidos como PRIMEIRO QUANTOS. Os da medição são recusados."""
    primeiro, quantos = map(int, argumentos) if argumentos else padrao
    if primeiro + quantos > PRIMEIRO_DA_MEDICAO:
        raise SystemExit(f"o currículo {PRIMEIRO_DA_MEDICAO} e os seguintes são da medição")
    return range(primeiro, primeiro + quantos)


def _mes(quando: int) -> str:
    return f"{quando // 12:04d}-{quando % 12 + 1:02d}"


def somar_meses(mes: str, quantos: int) -> str:
    ano, numero = map(int, mes.split("-"))
    return _mes(ano * 12 + numero - 1 + quantos)


def _ascii(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in decomposto if c.isascii() and c.isalnum())


def curriculo(numero: int) -> dict:
    """O currículo de número dado: datas coerentes, sem sobreposição nem campo obrigatório vazio."""
    sorteio = random.Random(f"{SEMENTE}-{numero}")  # noqa: S311
    da_medicao = numero >= PRIMEIRO_DA_MEDICAO
    fonte = vocabulario_da_medicao if da_medicao else vocabulario
    area = sorteio.choice(fonte.AREAS)
    nome = sorteio.choice(fonte.NOMES)
    sobrenomes = sorteio.sample(fonte.SOBRENOMES, sorteio.randint(1, 2))

    quantas = sorteio.choice([1, 1, 2, 2, 3, 4, 6])
    fim, experiencias = ULTIMO_MES - sorteio.randint(0, 18), []
    atual = sorteio.random() < 0.6
    for i in range(quantas):
        inicio = fim - sorteio.randint(3, 50)
        experiencias.append(
            {
                "empresa": sorteio.choice(area["empresas"]).format(sorteio.choice(fonte.LUGARES)),
                "cargo": sorteio.choice(area["cargos"]),
                "inicio": _mes(inicio),
                "fim": None if atual and i == 0 else _mes(fim),
                "descricao": " ".join(sorteio.sample(area["feitos"], sorteio.randint(1, 3))),
            }
        )
        fim = inicio - sorteio.randint(1, 14)
    formacoes = []
    for _ in range(sorteio.randint(0, 2)):
        formacoes.append(
            {
                "instituicao": sorteio.choice(fonte.INSTITUICOES).format(
                    sorteio.choice(fonte.LUGARES)
                ),
                "curso": sorteio.choice(area["cursos"]),
                "conclusao": _mes(fim),
            }
        )
        fim -= sorteio.randint(12, 48)
    return {
        "tipo": "curriculo",
        "nome": " ".join([nome, *sobrenomes]),
        "email": f"{_ascii(nome)}.{_ascii(sobrenomes[-1])}{numero}@exemplo.test",
        "experiencias": experiencias,
        "formacoes": formacoes,
        "habilidades": sorteio.sample(area["habilidades"], sorteio.randint(2, 4)),
    }
