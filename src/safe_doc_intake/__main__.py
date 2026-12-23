"""Linha de comando: python -m safe_doc_intake ARQUIVO [--conversor IMAGEM] [--hoje AAAA-MM-DD]"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .lancador import ConversorEmConteiner
from .pipe import processar


def main(argumentos: list[str] | None = None) -> int:
    analisador = argparse.ArgumentParser(prog="safe_doc_intake", description=__doc__)
    analisador.add_argument("arquivo", type=Path)
    analisador.add_argument("--hoje", type=date.fromisoformat, default=None)
    analisador.add_argument(
        "--conversor",
        metavar="IMAGEM",
        help="imagem do conversor isolado, para PDF e imagem; precisa do Docker no host",
    )
    analisador.add_argument("--runtime", help="runtime do contêiner, como runsc (gVisor)")
    opcoes = analisador.parse_args(argumentos)

    conversor = (
        ConversorEmConteiner(opcoes.conversor, runtime=opcoes.runtime) if opcoes.conversor else None
    )
    saida = processar(opcoes.arquivo.read_bytes(), conversor=conversor, hoje=opcoes.hoje)
    json.dump(saida, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
