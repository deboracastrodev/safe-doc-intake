"""As marcas do editor numa parte do DOCX: revisões, campos calculados e equações.

Cada parte passa por ``limpar``, que a deixa como a página final deve ficar e conta o que tirou.
"""

from __future__ import annotations

from collections import Counter
from copy import deepcopy

from lxml import etree

from .arvore import desembrulhar, filho, ligado, remover, somar
from .campos import achatar_campos
from .nomes import COM_ESPACOS, da_equacao, do_texto, nome_local

_EXCLUIDO = {"del", "moveFrom", "conflictDel"}
_INSERIDO = {"ins", "moveTo", "conflictIns"}
_CELULA = {"cellIns", "cellMerge", "cellDel"}
_SO_DO_EXCLUIDO = {"delText", "delInstrText"}

_COM_CONTEUDO = {"t", "sym", "drawing", "pict", "object"}
_ENTRE_PARAGRAFOS = {"bookmarkStart", "bookmarkEnd", "permStart", "permEnd", "proofErr"}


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
            desembrulhar(no)
    # Do último para o primeiro, o conteúdo de cada parágrafo muda de lugar uma vez só
    for paragrafo in reversed(juntar):
        _juntar_ao_seguinte(paragrafo)


# Equações

_ESCONDEM = {
    "e": ("phantPr", "show", False),
    "deg": ("radPr", "degHide", True),
    "sub": ("naryPr", "subHide", True),
    "sup": ("naryPr", "supHide", True),
}
"""Por pedaço da equação, a chave que o esconde: onde fica, como se chama e em que posição."""


def _escondido_na_equacao(no: etree._Element) -> bool:
    for pedaco in no.iterancestors():
        if regra := _ESCONDEM.get(da_equacao(pedaco)):
            onde, nome, posicao = regra
            propriedades = [f for f in pedaco.getparent() if da_equacao(f) == onde]
            chaves = [f for p in propriedades for f in p if da_equacao(f) == nome]
            if any(ligado(chave) == posicao for chave in chaves):
                return True
    return False


def _escrever_equacoes(raiz: etree._Element) -> None:
    """Escreve a equação como texto corrido: a imagem não tem o módulo que a desenha.

    Cada trecho leva a formatação dele, porque a letra pode ser branca, oculta ou de outra fonte.
    O que a equação manda não mostrar sai como texto oculto.
    """
    espaco = etree.QName(raiz).namespace
    formatacao = f"{{{espaco}}}rPr"
    for no in [n for n in raiz.iter() if da_equacao(n) == "oMath"]:
        for escrito in [n for n in no.iter() if nome_local(n) == "t"]:
            trecho = etree.Element(f"{{{espaco}}}r")
            trecho.extend(map(deepcopy, escrito.getparent().iterchildren(formatacao)))
            if _escondido_na_equacao(escrito):
                etree.SubElement(etree.SubElement(trecho, formatacao), f"{{{espaco}}}vanish")
            texto = etree.SubElement(trecho, f"{{{espaco}}}t", {COM_ESPACOS: "preserve"})
            texto.text = f"{escrito.text or ''} "
            no.addprevious(trecho)
        remover(no)
    for no in [n for n in raiz.iter() if da_equacao(n) == "oMathPara"]:
        desembrulhar(no)


def limpar(raiz: etree._Element) -> Counter[str]:
    """Aplica a versão final, tira os campos e as sobras. Devolve a contagem do que saiu."""
    revisoes = somar(raiz, {no: ["revisao"] for no in raiz.iter() if _e_revisao(no)})
    _versao_final(raiz)
    contagem = revisoes + achatar_campos(raiz)
    _escrever_equacoes(raiz)
    return contagem
