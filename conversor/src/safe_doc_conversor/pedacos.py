"""O que a pipe tira do DOCX antes do desenho.

O LibreOffice lê o documento como uma fila de marcas. Um pedaço com metade de um campo, ou com a
formatação de um vizinho, muda o que vem depois dele: sem o pedaço, a página mostraria o texto que
o original esconde. Por isso só sai coisa inteira, e qualquer outra rejeita o arquivo. O trecho que
a revisão excluiu não passa por aqui, porque pode ser qualquer um. O que escapar é da testemunha.
"""

from __future__ import annotations

from collections.abc import Callable, Collection

from lxml import etree

from . import Rejeitado
from .arvore import mais_de_fora, remover
from .campos import exigir_campos_inteiros
from .nomes import da_equacao, do_texto

_ATIVOS = {"altChunk", "altChunkPr", "control", "subDoc"}
_DA_FORMA = {"drawing", "txbxContent"}
_CONTEUDO = _DA_FORMA | {
    "fldSimple",
    "hyperlink",
    "ins",
    "oMath",
    "oMathPara",
    "object",
    "p",
    "pict",
    "r",
    "sdt",
    "sdtContent",
    "smartTag",
    "t",
    "tbl",
    "tc",
    "tr",
}
"""O que é conteúdo por si. O resto do formato diz algo do que está em volta."""


def _exigir(pedaco: etree._Element, permitidos: set[str]) -> None:
    exigir_campos_inteiros(pedaco)
    caminhada = etree.iterwalk(pedaco, events=("start",))
    for _, no in caminhada:
        if nome := do_texto(no) or da_equacao(no):
            if nome not in permitidos:
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            if no is not pedaco:
                caminhada.skip_subtree()


def exigir_inteiro(pedaco: etree._Element) -> None:
    _exigir(pedaco, _ATIVOS | _CONTEUDO)


def exigir_forma_inteira(forma: etree._Element) -> None:
    """O texto de um desenho fica todo em caixas."""
    _exigir(forma, _DA_FORMA)


def tirar(
    raiz: etree._Element,
    alvos: Collection[etree._Element],
    conferir: Callable[[etree._Element], None] = exigir_inteiro,
) -> None:
    """Confere e tira cada alvo. O que está dentro de outro sai com ele."""
    for no in mais_de_fora(raiz, alvos):
        conferir(no)
        remover(no)
