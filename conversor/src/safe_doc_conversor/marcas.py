"""As marcas do editor numa parte do DOCX: revisões, campos calculados e equações.

Cada parte passa por ``limpar``, que a deixa como a página final deve ficar e conta o que tirou.
"""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from itertools import groupby

from lxml import etree

from . import Rejeitado
from .arvore import desembrulhar, filho, ligado, mais_de_fora, remover, somar
from .campos import desativar_campos, limpar_campos
from .nomes import COM_ESPACOS, atributo_da_equacao, da_equacao, do_texto, nome_local
from .pedacos import tirar

_EXCLUIDO = {"del", "moveFrom", "conflictDel"}
_INSERIDO = {"ins", "moveTo", "conflictIns"}
_CELULA = {"cellIns", "cellMerge", "cellDel"}
_SO_DO_EXCLUIDO = {"delText", "delInstrText"}

_DO_CAMPO = {"ffData", "fldData", "numberingChange"}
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
    inicio = int(len(seguinte) > 0 and do_texto(seguinte[0]) == "pPr")
    seguinte[inicio:inicio] = [f for f in paragrafo if do_texto(f) != "pPr"] + entre
    remover(paragrafo)


def _tirar_excluido(no: etree._Element) -> None:
    """O marcador fica: ele pode cercar também o que não foi excluído."""
    for marcador in [n for n in no.iter() if do_texto(n) in ("bookmarkStart", "bookmarkEnd")]:
        no.addprevious(marcador)
    remover(no)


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
            _tirar_excluido(no)
    for no in list(raiz.iter()):
        nome = do_texto(no)
        if nome in _EXCLUIDO | _CELULA | _SO_DO_EXCLUIDO or nome.endswith("PrChange"):
            _tirar_excluido(no)
    for no in list(raiz.iter()):
        if do_texto(no) in _INSERIDO:
            desembrulhar(no)
    # Do último para o primeiro, o conteúdo de cada parágrafo muda de lugar uma vez só
    for paragrafo in reversed(juntar):
        _juntar_ao_seguinte(paragrafo)


# Campos


def _esvaziar_marcas(raiz: etree._Element) -> int:
    """Tira o que alguns programas gravam dentro da marca, onde nada aparece. Conta os com texto."""
    marcas = [no for no in raiz.iter() if do_texto(no) == "fldChar"]
    dentro = [no for marca in marcas for no in marca if do_texto(no) not in _DO_CAMPO]
    tirar(raiz, set(dentro))
    return sum(bool("".join(no.itertext()).strip()) for no in dentro)


# Equações

_ESCONDEM = {
    ("phantPr", "show", False): "e",
    ("radPr", "degHide", True): "deg",
    ("naryPr", "subHide", True): "sub",
    ("naryPr", "supHide", True): "sup",
}
"""Por chave da equação, o pedaço que ela esconde: onde ela fica, como se chama e em que posição."""


def _escondidos(equacao: etree._Element) -> set[etree._Element]:
    """O que a equação manda não mostrar."""
    mandados = set()
    for chave in equacao.iter():
        onde = chave.getparent()
        regra = (da_equacao(onde), da_equacao(chave), ligado(chave, atributo_da_equacao))
        if pedaco := _ESCONDEM.get(regra):
            mandados.add((onde.getparent(), pedaco))
    pedacos = {no for dono, nome in mandados for no in dono if da_equacao(no) == nome}
    return {no for pedaco in mais_de_fora(equacao, pedacos) for no in pedaco.iter()}


def _escrever_equacoes(raiz: etree._Element) -> None:
    """Escreve a equação como texto corrido: a imagem não tem o módulo que a desenha.

    Cada trecho leva a formatação dele, porque a letra pode ser branca, oculta ou de outra fonte.
    O que a equação manda não mostrar sai como texto oculto.
    """
    espaco = etree.QName(raiz).namespace
    formatacao = f"{{{espaco}}}rPr"
    for no in mais_de_fora(raiz, {n for n in raiz.iter() if da_equacao(n) == "oMath"}):
        escondidos = _escondidos(no)
        vistos = set()
        letras = [n for n in no.iter() if nome_local(n) == "t"]
        for dono, escritos in groupby(letras, etree._Element.getparent):
            if dono in vistos:
                # Um trecho no meio de outro, que o formato não prevê
                raise Rejeitado("ARQUIVO_ILEGIVEL")
            vistos.add(dono)
            trecho = etree.Element(f"{{{espaco}}}r")
            trecho.extend(map(deepcopy, dono.iterchildren(formatacao)))
            if dono in escondidos:
                etree.SubElement(etree.SubElement(trecho, formatacao), f"{{{espaco}}}vanish")
            for escrito in escritos:
                texto = etree.SubElement(trecho, f"{{{espaco}}}t", {COM_ESPACOS: "preserve"})
                texto.text = f"{escrito.text or ''} "
            no.addprevious(trecho)
        remover(no)
    for no in [n for n in raiz.iter() if da_equacao(n) == "oMathPara"]:
        desembrulhar(no)


def _das_equacoes(raiz: etree._Element) -> list[str]:
    """O que ``_escrever_equacoes`` põe à vista."""
    lidas = []
    for no in mais_de_fora(raiz, {n for n in raiz.iter() if da_equacao(n) == "oMath"}):
        escondidos = _escondidos(no)
        letras = (n for n in no.iter() if nome_local(n) == "t")
        lidas.append(" ".join(n.text or "" for n in letras if n.getparent() not in escondidos))
    return lidas


def so_desativar_marcas(raiz: etree._Element) -> list[str]:
    """Só tira o que é ativo nos campos. Devolve o que ``limpar`` escreveria: o valor no lugar de
    um campo e o texto no lugar de uma equação."""
    return desativar_campos(raiz) + _das_equacoes(raiz)


def limpar(raiz: etree._Element) -> Counter[str]:
    """Aplica a versão final e tira o que é ativo nos campos. Devolve a contagem."""
    revisoes = somar(raiz, {no: ["revisao"] for no in raiz.iter() if _e_revisao(no)})
    _versao_final(raiz)
    contagem = revisoes + Counter(texto_auxiliar=_esvaziar_marcas(raiz)) + limpar_campos(raiz)
    _escrever_equacoes(raiz)
    return contagem
