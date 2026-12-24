"""O que se faz com os nós de uma parte do DOCX, em qualquer das leituras."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection

from lxml import etree

from .nomes import atributo, do_texto, nome_local


def remover(no: etree._Element) -> None:
    if (pai := no.getparent()) is not None:
        pai.remove(no)


def mais_de_fora(raiz: etree._Element, alvos: Collection[etree._Element]) -> list[etree._Element]:
    """Os alvos que não estão dentro de outro. A raiz não entra."""
    achados = []
    caminhada = etree.iterwalk(raiz, events=("start",))
    for _, no in caminhada:
        if no is not raiz and no in alvos:
            achados.append(no)
            caminhada.skip_subtree()
    return achados


def desembrulhar(no: etree._Element) -> None:
    for filho in list(no):
        no.addprevious(filho)
    remover(no)


def filho(no: etree._Element, *caminho: str) -> etree._Element | None:
    for nome in caminho:
        no = next((f for f in no if do_texto(f) == nome), None)
        if no is None:
            return None
    return no


def ligado(no: etree._Element | None, ler: Callable[..., str] = atributo) -> bool:
    """Uma chave do formato: a presença liga, e o valor pode desligar."""
    return no is not None and ler(no, "val").lower() not in ("0", "false", "off", "no")


def somar(no: etree._Element, classes: dict[etree._Element, list[str]]) -> Counter[str]:
    """Soma as classes de cada nó. O desenho gravado em duas versões conta pela maior delas."""
    total = Counter(classes.get(no, ()))
    alternativa = nome_local(no) == "AlternateContent"
    for dentro in no:
        soma = somar(dentro, classes)
        total = total | soma if alternativa else total + soma
    return total
