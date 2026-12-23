"""Linha de comando: python -m safe_doc_intake ARQUIVO [--conversor IMAGEM [--desenhista IMAGEM]]"""

from __future__ import annotations

import argparse
import json
import signal
import sys
from datetime import date
from pathlib import Path

from .lancador import ConversorEmConteiner
from .pipe import processar_arquivo


def main(argumentos: list[str] | None = None) -> int:
    analisador = argparse.ArgumentParser(prog="safe_doc_intake", description=__doc__)
    analisador.add_argument("arquivo", type=Path)
    analisador.add_argument("--hoje", type=date.fromisoformat, default=None)
    analisador.add_argument(
        "--conversor",
        metavar="IMAGEM",
        help="imagem do conversor isolado, para PDF e imagem; precisa do Docker no host",
    )
    analisador.add_argument(
        "--desenhista", metavar="IMAGEM", help="imagem que desenha a página, para DOCX"
    )
    analisador.add_argument("--runtime", help="runtime do contêiner, como runsc (gVisor)")
    opcoes = analisador.parse_args(argumentos)

    if opcoes.desenhista and not opcoes.conversor:
        analisador.error("--desenhista precisa de --conversor")

    conversor = None
    if opcoes.conversor:
        conversor = ConversorEmConteiner(
            opcoes.conversor, desenhista=opcoes.desenhista, runtime=opcoes.runtime
        )
    saida = processar_arquivo(opcoes.arquivo, conversor=conversor, hoje=opcoes.hoje)
    json.dump(saida, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    # Sem isto, um SIGTERM mataria o processo e deixaria o contêiner do conversor rodando
    signal.signal(signal.SIGTERM, lambda numero, _: sys.exit(128 + numero))
    raise SystemExit(main())
