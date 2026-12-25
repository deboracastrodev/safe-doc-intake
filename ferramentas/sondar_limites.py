"""Sonda o tempo e a memória da conversão por número de páginas, sem contêiner.

Uso: taskset -c 0,1 uv run python ferramentas/sondar_limites.py
O ``taskset`` deixa dois processadores, como no contêiner. Precisa do LibreOffice para o DOCX.
Orienta os limites, e não é medição.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

import corpus_docx
import corpus_pdf
from bases import curriculo

PAGINAS = (1, 2, 5, 10)
LINHAS = 45
CONVERSOR = ("uv", "run", "--frozen", "--project", "conversor", "python", "-m")


def _linhas(numero: int) -> list[str]:
    """Uma página cheia de texto de currículo."""
    linhas = [
        linha
        for i in range(LINHAS)
        for linha in corpus_pdf.linhas_do_curriculo(curriculo(numero + i))
        if linha
    ]
    return linhas[:LINHAS]


def pdf(quantas: int) -> bytes:
    documento = corpus_pdf.Pdf()
    for numero in range(quantas):
        pagina = documento.pagina()
        for i, linha in enumerate(_linhas(numero)):
            y = corpus_pdf.ALTURA - corpus_pdf.MARGEM - 16 * i
            pagina.texto(corpus_pdf.MARGEM, y, 11, linha)
    return documento.bytes()


def docx(quantas: int) -> bytes:
    documento = corpus_docx.Docx()
    quebra = '<w:r><w:br w:type="page"/></w:r>'
    for numero in range(quantas):
        for i, linha in enumerate(_linhas(numero)):
            comeco = quebra if numero and not i else ""
            documento.corpo.append(corpus_docx.paragrafo(comeco, corpus_docx.trecho(linha)))
    return documento.bytes()


def rodar(*argumentos: str) -> tuple[bytes, str]:
    """A saída, o tempo e a maior memória que um processo da conversão chegou a ocupar."""
    with tempfile.TemporaryFile() as saida:
        inicio = time.monotonic()
        processo = subprocess.Popen([*CONVERSOR, *argumentos], stdout=saida)  # noqa: S603
        _, situacao, uso = os.wait4(processo.pid, 0)
        segundos = time.monotonic() - inicio
        saida.seek(0)
        lida = saida.read()
        # O conversor sai com zero quando rejeita, e o tempo de uma rejeição não mede nada
        if situacao or "erro" in json.loads(lida):
            raise SystemExit(f"{argumentos} terminou com {situacao}: {lida[:80]}")
        return lida, f"{segundos:.0f} s, {uso.ru_maxrss // 1024} MB"


def main() -> None:
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta, "documento")
        for quantas in PAGINAS:
            arquivo.write_bytes(pdf(quantas))
            print(f"PDF, {quantas} páginas: {rodar('safe_doc_conversor', 'pdf', str(arquivo))[1]}")
            arquivo.write_bytes(docx(quantas))
            desenho, uso = rodar("safe_doc_conversor.desenho", str(arquivo))
            print(f"DOCX, {quantas} páginas, desenho: {uso}")
            desenhos = []
            for nome, dados in json.loads(desenho).items():
                if nome in ("pronto", "original"):
                    desenhos.append(Path(pasta, nome))
                    desenhos[-1].write_bytes(base64.b64decode(dados))
            _, uso = rodar("safe_doc_conversor", "docx", str(arquivo), *map(str, desenhos))
            print(f"DOCX, {quantas} páginas, leitura: {uso}")


if __name__ == "__main__":
    main()
