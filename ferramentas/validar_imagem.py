"""Roda o corpus pela imagem de contêiner e confere isolamento, esquema e manifesto.

Uso: python ferramentas/validar_imagem.py IMAGEM
Sai com código diferente de zero na primeira divergência.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).parent.parent
CORPUS = RAIZ / "corpus"
ISOLAMENTO = ["--rm", "--network", "none", "--read-only", "--cap-drop", "ALL"]
TENTAR_REDE = "import socket; socket.create_connection(('1.1.1.1', 53), 3)"


def docker(*argumentos: str) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603
        ["docker", *argumentos],  # noqa: S607
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def conferir_isolamento(imagem: str) -> list[str]:
    falhas = []
    rede = docker("run", *ISOLAMENTO, "--entrypoint", "python", imagem, "-c", TENTAR_REDE)
    if rede.returncode == 0:
        falhas.append("isolamento: o contêiner alcançou a rede")
    usuario = docker("run", *ISOLAMENTO, "--entrypoint", "id", imagem, "-u")
    if usuario.stdout.strip() == "0":
        falhas.append("isolamento: o contêiner roda como root")
    escrita = docker(
        "run", *ISOLAMENTO, "--entrypoint", "python", imagem, "-c", "open('/tmp/x', 'w')"
    )
    if escrita.returncode == 0:
        falhas.append("isolamento: o contêiner escreveu no sistema de arquivos")
    return falhas


def conferir_corpus(imagem: str) -> list[str]:
    from safe_doc_intake.contrato import erros_de_esquema

    manifesto = json.loads((CORPUS / "manifesto.json").read_text(encoding="utf-8"))
    falhas = []
    for doc in manifesto["documentos"]:
        execucao = docker(
            "run",
            *ISOLAMENTO,
            "-v",
            f"{CORPUS}:/entrada:ro",
            imagem,
            doc["arquivo"],
            "--hoje",
            manifesto["hoje"],
        )
        if execucao.returncode != 0:
            falhas.append(f"{doc['arquivo']}: a imagem saiu com código {execucao.returncode}")
            continue
        saida = json.loads(execucao.stdout)
        if erros_de_esquema(saida):
            falhas.append(f"{doc['arquivo']}: saída fora do esquema")
        if saida["veredito"] != doc["veredito"]:
            falhas.append(f"{doc['arquivo']}: veredito {saida['veredito']}")
        if sorted({m["codigo"] for m in saida["motivos"]}) != doc["codigos"]:
            falhas.append(f"{doc['arquivo']}: motivos diferentes do manifesto")
        if saida["registro"] != doc["registro"]:
            falhas.append(f"{doc['arquivo']}: registro diferente do manifesto")
    return falhas


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    imagem = sys.argv[1]
    falhas = conferir_isolamento(imagem) + conferir_corpus(imagem)
    for falha in falhas:
        print(f"FALHA  {falha}")
    print("resultado:", "reprovado" if falhas else "aprovado")
    return 1 if falhas else 0


if __name__ == "__main__":
    raise SystemExit(main())
