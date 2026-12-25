"""Compara o reconhecedor da pipe com o Tesseract, em currículo sintético e em linhas de contato.

Uso: uv run --project conversor python ferramentas/sondar_reconhecedor.py [PRIMEIRO QUANTOS]
Precisa do Tesseract instalado, com os modelos por e eng. Orienta o código, e não é medição.
"""

from __future__ import annotations

import io
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterator
from functools import partial
from random import Random
from typing import NamedTuple

import pypdfium2
from PIL import Image

import corpus_pdf
from bases import curriculo, numeros_da_sondagem
from safe_doc_conversor.conversao import RESOLUCAO
from safe_doc_conversor.reconhecedor import Reconhecedor

LINHAS_DE_CONTATO = 30
PINTADAS: dict[str, Callable[[dict], bytes]] = {
    "11 pt": lambda registro: corpus_pdf.curriculo(registro)[0].bytes(),
    "8 pt": corpus_pdf.fonte_pequena,
    "6 pt": lambda registro: corpus_pdf.curriculo(registro, tamanho=6)[0].bytes(),
    "duas colunas": corpus_pdf.em_duas_colunas,
}
DIGITALIZADAS: dict[str, Callable[[dict], Image.Image]] = {
    "digitalizado": corpus_pdf.folha_de_scanner,
    "digitalizado torto": corpus_pdf.folha_torta,
    "digitalizado com sombra": partial(
        corpus_pdf.folha_de_scanner, sombra=0.5, contraste=0.6, desfoque=1
    ),
    "digitalizado sem foco": partial(corpus_pdf.folha_de_scanner, desfoque=2),
}
"""A 200 dpi e sem acento. Vão em PDF, e os dois leitores recebem o desenho que a pipe faz.

O acento que o leitor põe a mais não conta como erro: "Início" é a leitura certa de "Inicio"."""


class Pagina(NamedTuple):
    folha: str
    imagem: Image.Image
    linhas: list[str]


def _desenhar(pdf: bytes) -> Image.Image:
    return pypdfium2.PdfDocument(pdf)[0].render(scale=RESOLUCAO / 72).to_pil()


def _contatos(sorteio: Random) -> list[str]:
    nomes = ("ana.lima", "joao_souza", "m-ferreira", "carla.dias82", "iIl1.O0", "rui+vagas")
    casas = ("exemplo.test", "correio-exemplo.test", "mail.exemplo.test")
    linhas = []
    for i in range(LINHAS_DE_CONTATO):
        nome, casa = sorteio.choice(nomes), sorteio.choice(casas)
        numero = sorteio.randrange(10**4)
        linhas.append(
            (
                f"{nome}{numero}@{casa}",
                f"https://{casa}/in/{nome}-{numero:x}?v={i}",
                f"(11) 90000-{numero:04}",
            )[i % 3]
        )
    return linhas


def paginas(numeros: range) -> Iterator[Pagina]:
    for numero in numeros:
        registro = curriculo(numero)
        linhas = [linha for linha in corpus_pdf.linhas_do_curriculo(registro) if linha]
        for folha, gerar in PINTADAS.items():
            if corpus_pdf.cabe(registro, folha):
                partes = [parte for linha in linhas for parte in corpus_pdf.partes_na_coluna(linha)]
                desenhadas = partes if folha == "duas colunas" else linhas
                yield Pagina(folha, _desenhar(gerar(registro)), desenhadas)
        for folha, gerar in DIGITALIZADAS.items():
            if corpus_pdf.cabe(registro, folha):
                imagem = _desenhar(corpus_pdf.em_pdf(gerar(registro)))
                yield Pagina(folha, imagem, [corpus_pdf.sem_acento(linha) for linha in linhas])
        contatos = _contatos(Random(numero))  # noqa: S311
        for tamanho in (11, 8):
            pdf = corpus_pdf.Pdf()
            pagina = pdf.pagina()
            for i, linha in enumerate(contatos):
                pagina.texto(corpus_pdf.MARGEM, corpus_pdf.ALTURA - 70 - 20 * i, tamanho, linha)
            yield Pagina(f"contato, {tamanho} pt", _desenhar(pdf.bytes()), contatos)


def tesseract(pagina: Image.Image) -> list[str]:
    arquivo = io.BytesIO()
    pagina.save(arquivo, "PNG")
    comando = ["tesseract", "stdin", "stdout", "-l", "por+eng", "--dpi", str(RESOLUCAO)]
    saida = subprocess.run(  # noqa: S603
        comando, input=arquivo.getvalue(), capture_output=True, check=True
    )
    return saida.stdout.decode().splitlines()


def main() -> None:
    reconhecedor = Reconhecedor()
    leitores = {"rapidocr": lambda p: reconhecedor.ler(p).linhas, "tesseract": tesseract}
    contas: Counter = Counter()
    for folha, imagem, linhas in paginas(numeros_da_sondagem(sys.argv[1:], (100, 5))):
        esperadas = Counter(" ".join(linhas).split())
        contas[folha, "páginas"] += 1
        contas[folha, "linhas"] += len(linhas)
        contas[folha, "palavras"] += esperadas.total()
        for nome, ler in leitores.items():
            inicio = time.monotonic()
            lidas = [" ".join(linha.split()) for linha in ler(imagem)]
            contas[folha, nome, "segundos"] += time.monotonic() - inicio
            if folha in DIGITALIZADAS:
                lidas = [corpus_pdf.sem_acento(linha) for linha in lidas]
            contas[folha, nome, "linhas certas"] += (Counter(lidas) & Counter(linhas)).total()
            palavras = Counter(" ".join(lidas).split())
            contas[folha, nome, "palavras certas"] += (palavras & esperadas).total()
            contas[folha, nome, "palavras a mais"] += (palavras - esperadas).total()
    for folha in dict.fromkeys(chave[0] for chave in contas):
        total = {o_que: contas[folha, o_que] for o_que in ("páginas", "linhas", "palavras")}
        print(folha, total)
        for nome in leitores:
            conta = {k[2]: round(v, 1) for k, v in contas.items() if k[:2] == (folha, nome)}
            print(f"  {nome}: {conta}")


if __name__ == "__main__":
    main()
