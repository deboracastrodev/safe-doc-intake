"""O que se faz com os nós de uma parte do DOCX, em qualquer das leituras."""

from __future__ import annotations

from collections import Counter

from lxml import etree

from .nomes import atributo, atributo_da_equacao, do_texto, nome_local


def remover(no: etree._Element) -> None:
    if (pai := no.getparent()) is not None:
        pai.remove(no)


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


def ligado(no: etree._Element | None) -> bool:
    """Uma chave do formato: a presença liga, e o valor pode desligar."""
    if no is None:
        return False
    valor = atributo(no, "val") or atributo_da_equacao(no, "val")
    return valor.lower() not in ("0", "false", "off", "no")


def somar(no: etree._Element, classes: dict[etree._Element, list[str]]) -> Counter[str]:
    """Soma as classes de cada nó. O desenho gravado em duas versões conta pela maior delas."""
    total = Counter(classes.get(no, ()))
    alternativa = nome_local(no) == "AlternateContent"
    for dentro in no:
        soma = somar(dentro, classes)
        total = total | soma if alternativa else total + soma
    return total
