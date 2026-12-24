"""As marcas do editor numa parte do DOCX: revisões, campos calculados, equações e sobras.

Cada parte passa por ``limpar``, que a deixa como a página final deve ficar e conta o que tirou.
"""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass, field

from lxml import etree

from .nomes import atributo, da_equacao, do_texto, nome_local

_COM_ESPACOS = "{http://www.w3.org/XML/1998/namespace}space"

_EXCLUIDO = {"del", "moveFrom", "conflictDel"}
_INSERIDO = {"ins", "moveTo", "conflictIns"}
_CELULA = {"cellIns", "cellMerge", "cellDel"}
_SO_DO_EXCLUIDO = {"delText", "delInstrText"}

_CAMPOS_ATIVOS = {
    "DATABASE",
    "DDE",
    "DDEAUTO",
    "IMPORT",
    "INCLUDE",
    "INCLUDEPICTURE",
    "INCLUDETEXT",
    "LINK",
    "MACROBUTTON",
    "RD",
}
"""Buscam outro arquivo, falam com outro programa ou chamam macro."""

_CAMPOS_COMUNS = {
    "AUTHOR",
    "CREATEDATE",
    "DATE",
    "FILENAME",
    "MERGEFIELD",
    "NOTEREF",
    "NUMPAGES",
    "PAGE",
    "PAGEREF",
    "REF",
    "SAVEDATE",
    "SECTION",
    "SECTIONPAGES",
    "SEQ",
    "STYLEREF",
    "SYMBOL",
    "TIME",
    "TITLE",
    "TOC",
}
"""A instrução deles não traz texto livre. A de qualquer outro é contada como texto não lido."""

_COM_CONTEUDO = {"t", "sym", "drawing", "pict", "object"}
_ENTRE_PARAGRAFOS = {"bookmarkStart", "bookmarkEnd", "permStart", "permEnd", "proofErr"}


def remover(no: etree._Element) -> None:
    if (pai := no.getparent()) is not None:
        pai.remove(no)


def _desembrulhar(no: etree._Element) -> None:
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
    return no is not None and atributo(no, "val").lower() not in ("0", "false", "off", "no")


def somar(no: etree._Element, classes: dict[etree._Element, list[str]]) -> Counter[str]:
    """Soma as classes de cada nó. O desenho gravado em duas versões conta pela maior delas."""
    total = Counter(classes.get(no, ()))
    alternativa = nome_local(no) == "AlternateContent"
    for dentro in no:
        soma = somar(dentro, classes)
        total = total | soma if alternativa else total + soma
    return total


# Revisões


def _marcado(no: etree._Element, *caminho: str) -> bool:
    propriedades = filho(no, *caminho)
    return propriedades is not None and any(do_texto(f) in _EXCLUIDO for f in propriedades)


def _e_revisao(no: etree._Element) -> bool:
    nome = do_texto(no)
    if nome.endswith("PrChange"):
        # Mudança só de formato não conta. Com conteúdo dentro, ela esconde texto
        return any(nome_local(n) in _COM_CONTEUDO | _SO_DO_EXCLUIDO for n in no.iter())
    if nome in _SO_DO_EXCLUIDO:
        return not any(do_texto(pai) in _EXCLUIDO for pai in no.iterancestors())
    return nome in _EXCLUIDO | _INSERIDO | _CELULA


def _juntar_ao_seguinte(paragrafo: etree._Element) -> None:
    """Sem a marca de fim, o parágrafo continua no seguinte, que dá a formatação aos dois."""
    entre = []
    seguinte = paragrafo.getnext()
    while seguinte is not None and (
        do_texto(seguinte) in _ENTRE_PARAGRAFOS or "Range" in nome_local(seguinte)
    ):
        entre.append(seguinte)
        seguinte = seguinte.getnext()
    if seguinte is None or do_texto(seguinte) != "p":
        return
    inicio = int(filho(seguinte, "pPr") is not None)
    seguinte[inicio:inicio] = [f for f in paragrafo if do_texto(f) != "pPr"] + entre
    remover(paragrafo)


def _versao_final(raiz: etree._Element) -> None:
    """Aplica as revisões: o excluído sai e o inserido fica."""
    juntar = []
    for no in list(raiz.iter()):
        nome = do_texto(no)
        if nome == "p" and _marcado(no, "pPr", "rPr"):
            juntar.append(no)
        elif (nome == "tr" and _marcado(no, "trPr")) or (
            nome == "tc" and filho(no, "tcPr", "cellDel") is not None
        ):
            remover(no)
    for no in list(raiz.iter()):
        nome = do_texto(no)
        if nome in _EXCLUIDO | _CELULA | _SO_DO_EXCLUIDO or nome.endswith("PrChange"):
            remover(no)
    for no in list(raiz.iter()):
        if do_texto(no) in _INSERIDO:
            _desembrulhar(no)
    # Do último para o primeiro, o conteúdo de cada parágrafo muda de lugar uma vez só
    for paragrafo in reversed(juntar):
        _juntar_ao_seguinte(paragrafo)


# Campos calculados


@dataclass
class _Campo:
    inicio: etree._Element
    instrucao: str = ""
    separado: bool = False
    marcas: list[etree._Element] = field(default_factory=list)
    na_instrucao: list[etree._Element] = field(default_factory=list)


def _classes_do_campo(instrucao: str) -> list[str]:
    palavra = (instrucao.split() or [""])[0].upper()
    if palavra in _CAMPOS_ATIVOS:
        return ["acao"]
    if palavra == "HYPERLINK":
        return ["link"]
    if palavra.startswith("FORM"):
        return ["campo"]
    return [] if palavra in _CAMPOS_COMUNS or not palavra else ["texto_auxiliar"]


def _campos(raiz: etree._Element) -> tuple[list[_Campo], list[_Campo], list[etree._Element]]:
    """Os campos fechados, os que nunca fecham e as instruções fora do lugar."""
    abertos: list[_Campo] = []
    sem_resultado: list[_Campo] = []  # dos abertos, os que ainda estão na instrução
    fechados: list[_Campo] = []
    soltas = []
    for no in raiz.iter():
        nome = do_texto(no)
        if nome == "fldChar":
            tipo = atributo(no, "fldCharType")
            if tipo == "begin":
                abertos.append(_Campo(no))
                sem_resultado.append(abertos[-1])
            if not abertos:
                continue
            abertos[-1].marcas.append(no)
            if tipo in ("separate", "end") and not abertos[-1].separado:
                abertos[-1].separado = True
                sem_resultado.pop()
            if tipo == "end":
                fechados.append(abertos.pop())
        elif nome == "instrText":
            if abertos and not abertos[-1].separado:
                abertos[-1].instrucao += no.text or ""
                abertos[-1].marcas.append(no)
            else:
                soltas.append(no)
        elif nome_local(no) in _COM_CONTEUDO and sem_resultado:
            sem_resultado[0].na_instrucao.append(no)
    return fechados, abertos, soltas


def _achatar_campos(raiz: etree._Element) -> Counter[str]:
    """Troca cada campo calculado pelo último resultado gravado, e conta o que saiu.

    O campo de formulário fica: o valor da lista só existe dentro dele.
    """
    classes: dict[etree._Element, list[str]] = {}
    tirar = []
    fechados, sem_fim, soltas = _campos(raiz)
    for campo in fechados + sem_fim:
        classes[campo.inicio] = _classes_do_campo(campo.instrucao)
        if classes[campo.inicio] != ["campo"]:
            tirar += campo.marcas
    for campo in fechados:
        # O que está na instrução não é resultado, e a página não o mostra
        tirar += campo.na_instrucao
        if any(nome_local(n) != "t" or (n.text or "").strip() for n in campo.na_instrucao):
            classes[campo.inicio] = sorted({*classes[campo.inicio], "texto_auxiliar"})
    for no in soltas:
        tirar.append(no)
        classes[no] = ["texto_auxiliar"]
    simples = [no for no in raiz.iter() if do_texto(no) == "fldSimple"]
    for no in simples:
        classes[no] = _classes_do_campo(atributo(no, "instr"))
    contagem = somar(raiz, classes)
    for no in tirar:
        remover(no)
    for no in simples:
        if classes[no] != ["campo"]:
            _desembrulhar(no)
    return contagem


# Equações


def _escrever_equacoes(raiz: etree._Element) -> None:
    """Escreve a equação como texto corrido: a imagem não tem o módulo que a desenha.

    Cada trecho leva a formatação dele, porque a letra pode ser branca, oculta ou de outra fonte.
    """
    espaco = etree.QName(raiz).namespace
    formatacao = f"{{{espaco}}}rPr"
    for no in [n for n in raiz.iter() if da_equacao(n) == "oMath"]:
        for escrito in [n for n in no.iter() if nome_local(n) == "t"]:
            trecho = etree.Element(f"{{{espaco}}}r")
            trecho.extend(map(deepcopy, escrito.getparent().iterchildren(formatacao)))
            texto = etree.SubElement(trecho, f"{{{espaco}}}t", {_COM_ESPACOS: "preserve"})
            texto.text = f"{escrito.text or ''} "
            no.addprevious(trecho)
        remover(no)
    for no in [n for n in raiz.iter() if da_equacao(n) == "oMathPara"]:
        _desembrulhar(no)


def limpar(raiz: etree._Element) -> Counter[str]:
    """Aplica a versão final, tira os campos e as sobras. Devolve a contagem do que saiu."""
    revisoes = somar(raiz, {no: ["revisao"] for no in raiz.iter() if _e_revisao(no)})
    _versao_final(raiz)
    contagem = revisoes + _achatar_campos(raiz)
    _escrever_equacoes(raiz)
    return contagem
