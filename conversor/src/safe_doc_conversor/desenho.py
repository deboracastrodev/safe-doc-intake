"""python -m safe_doc_conversor.desenho ARQUIVO. Desenha um DOCX e escreve o PDF num JSON.

Roda na imagem do desenhista, a única que tem o LibreOffice.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from . import Rejeitado
from .docx import preparar, tirar_formas_ocultas
from .pacote import abrir

_FILTRO = "pdf:writer_pdf_Export:" + json.dumps(
    {
        # Campo de formulário ficaria fora da camada de texto, e a página o mostra
        "ExportFormFields": {"type": "boolean", "value": "false"},
        # O comentário viraria um ícone desenhado por cima do texto
        "ExportNotes": {"type": "boolean", "value": "false"},
    }
)


_MORTO_POR_SINAL = 128


def _soffice(pasta: Path, *argumentos: str) -> tuple[int, str]:
    comando = ["soffice", f"-env:UserInstallation={(pasta / 'perfil').as_uri()}", *argumentos]
    execucao = subprocess.run(  # noqa: S603
        comando, stdin=subprocess.DEVNULL, capture_output=True, check=False
    )
    return execucao.returncode, execucao.stdout.decode(errors="replace")


def desenhar(caminho: str) -> dict:
    pacote = abrir(caminho)
    preparar(pacote)
    tirar_formas_ocultas(pacote)
    with tempfile.TemporaryDirectory() as temporaria:
        pasta = Path(temporaria)
        final = pasta / "documento.docx"
        final.write_bytes(pacote.bytes())
        opcoes = ("--headless", "--norestore", "--infilter=MS Word 2007 XML")
        codigo, _ = _soffice(
            pasta, *opcoes, "--convert-to", _FILTRO, "--outdir", str(pasta), str(final)
        )
        desenho = final.with_suffix(".pdf")
        if codigo >= _MORTO_POR_SINAL:
            # Quem lança precisa saber que o LibreOffice foi morto, e não que o arquivo é ruim
            raise SystemExit(codigo)
        if not desenho.exists():
            raise Rejeitado("ARQUIVO_ILEGIVEL")
        versao = re.match(r"LibreOffice [0-9.]+", _soffice(pasta, "--version")[1])
        return {
            "versao": versao[0] if versao else "LibreOffice",
            "pdf": base64.b64encode(desenho.read_bytes()).decode(),
        }


def main(argumentos: list[str]) -> int:
    try:
        saida = desenhar(argumentos[0])
    except Rejeitado as erro:
        saida = {"erro": erro.codigo}
    except Exception:
        saida = {"erro": "ARQUIVO_ILEGIVEL"}
    json.dump(saida, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
