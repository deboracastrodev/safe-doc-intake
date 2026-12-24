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

_REVISAO = "/org.openoffice.Office.Writer/Revision"
_COR_DO_TEXTO = -0x7F000001
"""Para o LibreOffice, a que o texto já tem. O padrão, -1, é a cor do autor da revisão."""
_AJUSTES = {
    **{
        f"TextDisplay/{mudanca}": {"Attribute": 0, "Color": _COR_DO_TEXTO}
        for mudanca in ("Insert", "Delete", "ChangedAttribute")
    },
    "LinesChanged": {"Mark": 0},
}
_CONFIGURACAO = (
    '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
    + "".join(
        f'<item oor:path="{_REVISAO}/{grupo}"><prop oor:name="{nome}" oor:op="fuse">'
        f"<value>{valor}</value></prop></item>"
        for grupo, ajustes in _AJUSTES.items()
        for nome, valor in ajustes.items()
    )
    + "</oor:items>"
)
"""O texto com revisão sai como os outros, sem cor de autor, sublinhado, risco nem barra na margem.
O reconhecedor errava a linha com eles, e o inserido em branco aparecia."""


def _soffice(perfil: Path, *argumentos: str) -> tuple[int, str]:
    comando = ["soffice", f"-env:UserInstallation={perfil.as_uri()}", *argumentos]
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


def _em_pdf(pasta: Path, nome: str, docx: bytes) -> str:
    """Cada desenho tem um lançamento e um perfil só dele.

    O LibreOffice guarda a fonte embutida de um documento para o seguinte, e a do pronto mudaria a
    página do original.
    """
    arquivo, perfil = pasta / f"{nome}.docx", pasta / f"perfil{nome}"
    arquivo.write_bytes(docx)
    (perfil / "user").mkdir(parents=True)
    (perfil / "user/registrymodifications.xcu").write_text(_CONFIGURACAO)
    opcoes = ("--headless", "--norestore", "--infilter=MS Word 2007 XML")
    saida = ("--convert-to", _FILTRO, "--outdir", str(pasta))
    codigo, _ = _soffice(perfil, *opcoes, *saida, str(arquivo))
    if codigo >= _MORTO_POR_SINAL:
        # Quem lança precisa saber que o LibreOffice foi morto, e não que o arquivo é ruim
        raise SystemExit(codigo)
    desenho = arquivo.with_suffix(".pdf")
    if not desenho.exists():
        raise Rejeitado("ARQUIVO_ILEGIVEL")
    return base64.b64encode(desenho.read_bytes()).decode()


def desenhar(caminho: str) -> dict:
    with tempfile.TemporaryDirectory() as temporaria:
        pasta = Path(temporaria)
        versao = re.match(r"LibreOffice [0-9.]+", _soffice(pasta / "perfil", "--version")[1])
        return {
            "versao": versao[0] if versao else "LibreOffice",
            # O nome pode sair na página, por um campo, e a comparação das duas não olha algarismo
            "pronto": _em_pdf(pasta, "1", _pronto(caminho)),
            "original": _em_pdf(pasta, "2", _original(caminho)),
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
