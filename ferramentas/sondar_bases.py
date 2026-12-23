"""Passa currículos sorteados, em PDF, pelo conversor e pela pipe, e conta campo errado.

Uso: uv run python ferramentas/sondar_bases.py [PRIMEIRO QUANTOS]
Usa o extrator de regra e o conversor sem contêiner. Só para documento gerado aqui: o isolamento
fica de fora. Orienta o código, e não é resultado de medição.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
from collections import Counter
from datetime import date
from pathlib import Path

import corpus_pdf
from bases import curriculo
from gerar_corpus import HOJE
from safe_doc_intake.conversao import Convertido, ler_saida_do_conversor
from safe_doc_intake.pipe import processar

LINHAS_NA_PAGINA = 40
LAYOUTS = {
    "corrido": corpus_pdf.em_varias_paginas,
    "8 pt": corpus_pdf.fonte_pequena,
    "duas colunas": corpus_pdf.em_duas_colunas,
    "data à direita": corpus_pdf.data_a_direita,
}
SERVIDOR = """
import json, sys
from safe_doc_conversor.conversao import converter
for linha in sys.stdin:
    print(json.dumps(converter("pdf", linha.strip())), flush=True)
"""


class ConversorSemConteiner:
    """Um processo só, para não carregar o reconhecedor a cada documento."""

    def __init__(self, pasta: str) -> None:
        self._arquivo = Path(pasta, "documento.pdf")
        comando = ["uv", "run", "--frozen", "--project", "conversor", "python", "-c", SERVIDOR]
        self._processo = subprocess.Popen(  # noqa: S603
            comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )

    def converter(self, tipo: str, dados: bytes) -> Convertido:
        self._arquivo.write_bytes(dados)
        self._processo.stdin.write(f"{self._arquivo}\n")
        self._processo.stdin.flush()
        return ler_saida_do_conversor(self._processo.stdout.readline().encode())

    def encerrar(self) -> None:
        self._processo.stdin.close()
        self._processo.wait()


def cabe(gabarito: dict, layout: str) -> bool:
    """Só o layout corrido passa para outra página. Nos demais, o que não cabe seria cortado."""
    linhas = corpus_pdf.linhas_do_curriculo(gabarito)
    if layout == "duas colunas":
        esquerda = linhas[: linhas.index("Formação")]
        return sum(len(textwrap.wrap(linha, 45)) or 1 for linha in esquerda) <= LINHAS_NA_PAGINA
    return layout == "corrido" or len(linhas) <= LINHAS_NA_PAGINA


def errados(esperado, lido, caminho: str = "") -> list[tuple[str, object, object]]:
    if isinstance(esperado, dict) and isinstance(lido, dict):
        pares = [(esperado[c], lido.get(c), f"{caminho}/{c}") for c in esperado]
    elif isinstance(esperado, list) and isinstance(lido, list) and len(esperado) == len(lido):
        pares = [(e, v, caminho) for e, v in zip(esperado, lido, strict=True)]
    else:
        return [] if esperado == lido else [(caminho, esperado, lido)]
    return [erro for par in pares for erro in errados(*par)]


def main() -> None:
    primeiro, quantos = map(int, sys.argv[1:3]) if len(sys.argv) > 2 else (0, 10)
    contas = Counter()
    with tempfile.TemporaryDirectory() as pasta:
        conversor = ConversorSemConteiner(pasta)
        for numero in range(primeiro, primeiro + quantos):
            gabarito = curriculo(numero)
            for layout, gerar in LAYOUTS.items():
                if not cabe(gabarito, layout):
                    continue
                saida = processar(
                    gerar(gabarito), conversor=conversor, hoje=date.fromisoformat(HOJE)
                )
                erros = errados(gabarito, saida["registro"])
                contas[layout, "páginas"] += 1
                contas[layout, "com campo errado"] += bool(erros)
                contas[layout, "com alarme"] += bool(saida["motivos"])
                for caminho, esperado, lido in erros:
                    print(json.dumps([numero, layout, caminho, esperado, lido], ensure_ascii=False))
        conversor.encerrar()
    for (layout, conta), total in contas.items():
        print(f"{layout}, {conta}: {total}")


if __name__ == "__main__":
    main()
