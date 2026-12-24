"""Roda o piloto pago: o corpus de medição em três braços, por um modelo, com teto de gasto.

Uso: python ferramentas/pilotar.py converter CORPUS PASTA --conversor I --desenhista I
     python ferramentas/pilotar.py rodar CORPUS PASTA MODELO PROVEDOR --teto DOLARES
            --preco ENTRADA SAIDA    (dólares por milhão de tokens)
O piloto não entra no resultado da medição. Ele não roda no teste automático nem no CI.

``PASTA`` guarda a conversão e cada resposta do modelo. Rodar de novo só chama o que falta: refazer
a conta não gasta nada, e uma falha do provedor é repetida fora da pipe, como pede o protocolo. O
teto soma tudo o que ``PASTA`` já registra, de todos os modelos, e só um processo por vez a usa. Um
documento com o mesmo texto de outro reaproveita a resposta dele.

Os laudos vão para ``PASTA/laudos/NOME DO CORPUS/``, um arquivo por modelo, provedor e repetição.
A chave vem de OPENROUTER_API_KEY e não é gravada.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bracos import BRACOS, ConversorComMemoria, abrir_corpus, converter_corpus, rodar_linha
from gasto import Caixa, ClienteQueGrava, fixar_origem, nome_da_rodada
from safe_doc_intake.conversao import Conversor
from safe_doc_intake.lancador import ConversorEmConteiner
from safe_doc_intake.modelo import Cliente, Pedido
from safe_doc_intake.openrouter import ClienteOpenRouter


def rodar(
    corpus: Path, cliente: Cliente, conversor: Conversor, simultaneas: int = 8
) -> Iterator[dict]:
    """Uma linha por documento e braço. Falha do provedor sai em ``falha``, sem laudo."""
    itens, hoje = abrir_corpus(corpus)
    tarefas = [(item, braco) for item in itens for braco in BRACOS]
    with ThreadPoolExecutor(simultaneas) as fila:
        yield from fila.map(
            lambda tarefa: rodar_linha(corpus, *tarefa, cliente, conversor, hoje), tarefas
        )


def identidade(imagem: str) -> str:
    comando = ["docker", "image", "inspect", "--format", "{{.Id}}", imagem]
    return subprocess.run(  # noqa: S603
        comando, capture_output=True, text=True, check=True
    ).stdout.strip()


def _converter(opcoes: argparse.Namespace) -> None:
    pasta = opcoes.pasta / "conversao"
    imagens = {"conversor": opcoes.conversor, "desenhista": opcoes.desenhista}
    fixar_origem(pasta, {nome: identidade(imagem) for nome, imagem in imagens.items()})
    real = ConversorEmConteiner(opcoes.conversor, desenhista=opcoes.desenhista)
    itens, _ = abrir_corpus(opcoes.corpus)
    memoria = ConversorComMemoria(pasta, real)
    print(converter_corpus(opcoes.corpus, itens, memoria, opcoes.simultaneas))


def _rodar(opcoes: argparse.Namespace) -> None:
    provedor = ClienteOpenRouter(opcoes.modelo, opcoes.provedor, os.environ["OPENROUTER_API_KEY"])
    nome = nome_da_rodada(opcoes.modelo, opcoes.provedor, opcoes.repeticao)
    fixar_origem(opcoes.pasta / nome, provedor.corpo(Pedido("", "", {})))
    caixa = Caixa(opcoes.pasta / "gasto.jsonl", opcoes.teto)
    cliente = ClienteQueGrava(provedor, opcoes.pasta / nome, caixa, opcoes.preco)
    conversor = ConversorComMemoria(opcoes.pasta / "conversao")
    linhas = list(rodar(opcoes.corpus, cliente, conversor, opcoes.simultaneas))
    laudos = opcoes.pasta / "laudos" / opcoes.corpus.resolve().name
    laudos.mkdir(parents=True, exist_ok=True)
    with (laudos / f"{nome}.jsonl").open("w", encoding="utf-8") as arquivo:
        arquivo.writelines(json.dumps(linha) + "\n" for linha in linhas)
    falhas = sum("falha" in linha for linha in linhas)
    print(f"{len(linhas)} resultados, {falhas} sem laudo. Gasto somado: US$ {caixa.gasto:.4f}")


def main() -> None:
    analisador = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    comandos = analisador.add_subparsers(required=True)
    converter = comandos.add_parser("converter")
    converter.set_defaults(funcao=_converter)
    rodada = comandos.add_parser("rodar")
    rodada.set_defaults(funcao=_rodar)
    for comando in (converter, rodada):
        comando.add_argument("corpus", type=Path)
        comando.add_argument("pasta", type=Path)
        comando.add_argument("--simultaneas", type=int, default=4)
    converter.add_argument("--conversor", required=True)
    converter.add_argument("--desenhista", required=True)
    rodada.add_argument("modelo")
    rodada.add_argument("provedor")
    rodada.add_argument("--teto", type=float, required=True)
    rodada.add_argument("--preco", type=float, nargs=2, required=True)
    rodada.add_argument("--repeticao", type=int, default=1)
    opcoes = analisador.parse_args()
    opcoes.pasta.mkdir(parents=True, exist_ok=True)
    opcoes.funcao(opcoes)


if __name__ == "__main__":
    main()
