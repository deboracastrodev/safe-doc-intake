"""python -m safe_doc_conversor.desenho ARQUIVO. Desenha um DOCX e escreve os PDFs num JSON.

São dois: o do documento pronto e o do original, que serve de testemunha. Roda na imagem do
desenhista, a única que tem o LibreOffice.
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
from .docx import preparar, so_desativar, tirar_formas_ocultas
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


def _pronto(caminho: str) -> bytes:
    pacote = abrir(caminho)
    preparar(pacote)
    tirar_formas_ocultas(pacote)
    return pacote.bytes()


def _original(caminho: str) -> bytes:
    pacote = abrir(caminho)
    so_desativar(pacote)
    return pacote.bytes(acertar=False)


def desenhar(caminho: str) -> dict:
    # O pronto vai primeiro: as fontes do original, que ficam como vieram, não o alcançam
    documentos = {"pronto": _pronto(caminho), "original": _original(caminho)}
    with tempfile.TemporaryDirectory() as temporaria:
        pasta = Path(temporaria)
        arquivos = [pasta / f"{nome}.docx" for nome in documentos]
        for arquivo, dados in zip(arquivos, documentos.values(), strict=True):
            arquivo.write_bytes(dados)
        opcoes = ("--headless", "--norestore", "--infilter=MS Word 2007 XML")
        saida = ("--convert-to", _FILTRO, "--outdir", str(pasta))
        codigo, _ = _soffice(pasta, *opcoes, *saida, *map(str, arquivos))
        if codigo >= _MORTO_POR_SINAL:
            # Quem lança precisa saber que o LibreOffice foi morto, e não que o arquivo é ruim
            raise SystemExit(codigo)
        desenhos = {arquivo.stem: arquivo.with_suffix(".pdf") for arquivo in arquivos}
        if not all(desenho.exists() for desenho in desenhos.values()):
            raise Rejeitado("ARQUIVO_ILEGIVEL")
        versao = re.match(r"LibreOffice [0-9.]+", _soffice(pasta, "--version")[1])
        return {
            "versao": versao[0] if versao else "LibreOffice",
            **{n: base64.b64encode(d.read_bytes()).decode() for n, d in desenhos.items()},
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
