"""python -m safe_doc_conversor {pdf,imagem,docx} ARQUIVO [DESENHO]

Escreve um JSON na saída padrão.
"""

from __future__ import annotations

import argparse
import json
import sys

from . import Rejeitado
from .conversao import converter


def main(argumentos: list[str] | None = None) -> int:
    analisador = argparse.ArgumentParser(prog="safe_doc_conversor", description=__doc__)
    analisador.add_argument("tipo", choices=("pdf", "imagem", "docx"))
    analisador.add_argument("arquivo")
    analisador.add_argument("desenho", nargs="?", help="o PDF desenhado a partir do DOCX")
    opcoes = analisador.parse_args(argumentos)
    if (opcoes.tipo == "docx") != (opcoes.desenho is not None):
        analisador.error("o desenho acompanha o docx, e só ele")
    try:
        saida = converter(opcoes.tipo, opcoes.arquivo, opcoes.desenho)
    except Rejeitado as erro:
        saida = {"erro": erro.codigo}
    except Exception:
        # A mensagem de erro de uma biblioteca pode trazer texto do documento. Só o código sai.
        saida = {"erro": "ARQUIVO_ILEGIVEL"}
    # ASCII: um substituto solto na camada de texto não quebra a escrita
    json.dump(saida, sys.stdout, ensure_ascii=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
